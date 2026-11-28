"""Compile the actual C++ lease and exercise response-lifetime ownership."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT=Path(__file__).resolve().parents[2]

class Lease(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.root=Path(cls.temp.name)
        source=cls.root/'probe.cpp'
        source.write_text(r'''
#include "harmonyos/inference_admission.h"
#include "tools/server/server-http.h"
#include <iostream>
int main(int argc,char **argv) {
  const auto cancelled=[&](){ return std::string(argv[2])=="cancel"; };
  try {
    auto lease=harmony_admission::lease::acquire("/completion",cancelled,argv[1],[&](){return std::string(argv[2])!="background";},std::string(argv[2])=="stream"?5000:100);
    auto request=std::make_shared<server_http_req>(server_http_req{{},{},"/completion","","",{},cancelled});
    request->harmony_admission=lease;lease.reset();
    auto streaming=request;request.reset();
    std::cout<<"READY"<<std::endl;
    std::string line;std::getline(std::cin,line);
    streaming.reset();std::cout<<"DONE"<<std::endl;
    return 0;
  } catch(const std::exception &e) {std::cout<<e.what()<<std::endl;return 2;}
}
''')
        cls.exe=cls.root/'probe'
        subprocess.run(['c++','-std=c++17','-pthread','-D__OHOS__','-I',str(ROOT),str(source),'-o',str(cls.exe)],check=True,capture_output=True)
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def test_response_keeps_lease_until_stream_released(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);p=subprocess.Popen([str(self.exe),directory,'stream'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
            try:
                until=time.monotonic()+2;requests=[]
                while time.monotonic()<until:
                    requests=list(root.glob('*.req'))
                    if requests:break
                    time.sleep(.001)
                self.assertEqual(len(requests),1)
                self.assertEqual(len(requests[0].read_text().split()),2)
                requests[0].with_suffix('.ack').write_text('ok\n')
                assert p.stdout is not None
                self.assertEqual(p.stdout.readline().strip(),'READY')
                self.assertTrue(requests[0].exists(),'released while stream still owns request')
                out,_=p.communicate('\n',timeout=3);self.assertEqual(p.returncode,0,out)
                self.assertEqual(list(root.iterdir()),[])
            finally:
                if p.poll() is None:p.kill();p.communicate()
    def test_host_ack_cannot_bypass_background_placement(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);p=subprocess.Popen([str(self.exe),directory,'background'],stdout=subprocess.PIPE,text=True)
            try:
                until=time.monotonic()+2
                while time.monotonic()<until:
                    requests=list(root.glob('*.req'))
                    if requests:
                        requests[0].with_suffix('.ack').write_text('ok\n');break
                    time.sleep(.001)
                out,_=p.communicate(timeout=3)
                self.assertEqual(p.returncode,2,out)
                self.assertNotIn('READY',out)
                self.assertEqual(list(root.iterdir()),[])
            finally:
                if p.poll() is None:p.kill();p.communicate()

    def test_cancel_and_timeout_release_all_files(self):
        for action in ['cancel','run']:
            with self.subTest(action=action),tempfile.TemporaryDirectory() as directory:
                p=subprocess.run([str(self.exe),directory,action],text=True,capture_output=True,timeout=3)
                self.assertEqual(p.returncode,2,p.stdout)
                self.assertEqual(list(Path(directory).iterdir()),[])

class Preparation(unittest.TestCase):
    def test_real_server_hook_is_idempotent_and_before_compute(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('prepare_admission', ROOT/'harmonyos/tools/prepare_inference_admission.py')
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        prepare = module.prepare
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'tools/server').mkdir(parents=True)
            for name in ['server-http.h','server-http.cpp']:shutil.copyfile(ROOT/'tools/server'/name,root/'tools/server'/name)
            prepare(root,ROOT/'harmonyos');before=(root/'tools/server/server-http.cpp').read_text()
            prepare(root,ROOT/'harmonyos');self.assertEqual(before,(root/'tools/server/server-http.cpp').read_text())
            post=before[before.index('void server_http_context::post('):]
            self.assertLess(post.index('harmony_admission::lease::acquire'),post.index('response = handler(*request)'))
