"""Exercise resource changes and chunk coverage without a device or model."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class CpuPolicy(unittest.TestCase):
    def test_resource_changes_and_chunk_coverage(self):
        source = r'''
#include "ggml/src/ggml-cpu/harmony-policy.h"
#include <assert.h>
#include <limits.h>
int main(void) {
    bool list[HARMONY_CPU_LIMIT]={false};
    assert(harmony_parse_cpu_list(" 0-3,8,10-12\n",list));
    assert(list[0]&&list[3]&&list[8]&&list[12]&&!list[4]);
    assert(!harmony_parse_cpu_list("2-1",list));
    assert(!harmony_parse_cpu_list("0,",list));
    assert(!harmony_parse_cpu_list("",list));
    assert(!harmony_parse_cpu_list("512",list));
    struct harmony_topology t = {0};
    bool allowed[HARMONY_CPU_LIMIT] = {0};
    for (int i=0;i<HARMONY_CPU_LIMIT;i++) t.sibling[i]=i;
    for (int i=0;i<20;i++) {
        allowed[i]=true;t.sibling[i]=i/2*2;t.capacity[i]=i<4?688:i<12?888:1024;
    }
    assert(harmony_poll_rounds(50,1,0)==0);
    assert(harmony_poll_rounds(50,8,16)>0);
    assert(harmony_poll_rounds(50,8,8)==0);
    assert(harmony_poll_rounds(50,8,16)>0);
    assert(harmony_poll_rounds(0,1,16)==0);
#if defined(__OHOS__) && defined(__aarch64__)
    assert(harmony_policy_mode(NULL)==5);
#else
    assert(harmony_policy_mode(NULL)==0);
#endif
    assert(harmony_policy_mode("off")==0);
    assert(harmony_policy_mode("balanced")==1);
    assert(harmony_policy_mode("adaptive")==2);
    assert(harmony_policy_mode("physical")==4);
    assert(harmony_policy_mode("managed")==5);
    assert(harmony_foreground_thread_limit(10)==8);
    assert(harmony_foreground_thread_limit(2)==1);
    assert(harmony_request_share(8,3,4)==6);
    assert(harmony_request_share(4,1,5)==1);
    assert(harmony_request_share(8,0,0)==8);
    assert(harmony_request_share(8,1,2)==4);
    FILE * snapshot = tmpfile();
    assert(snapshot);
    fputs("invalid\n30001 2 3\n30002 1 3\n30003 4 3\n", snapshot);
    rewind(snapshot);
    assert(harmony_read_budget(snapshot, 30001, 8)==5);
    rewind(snapshot);
    assert(harmony_read_budget(snapshot, 30002, 8)==2);
    rewind(snapshot);
    assert(harmony_read_budget(snapshot, 30003, 8)==8);
    rewind(snapshot);
    assert(harmony_read_budget(snapshot, 30004, 8)==8);
    fclose(snapshot);
    assert(harmony_policy_mode("auto")==3);
    struct harmony_search search={0};
    int choice=harmony_search_choose(&search,123,16,9);
    assert(choice==16);harmony_search_record(&search,1000);
    for(int i=0;i<9;i++) {
        choice=harmony_search_choose(&search,123,16,9);
        assert(choice==16||choice==9||choice==8);
        harmony_search_record(&search,i>=6?9000:choice==16?160:choice==9?90:60);
    }
    assert(harmony_search_choose(&search,123,16,9)==8);
    for(int i=0;i<20;i++){harmony_search_record(&search,60);assert(harmony_search_choose(&search,123,16,9)==8);}
    assert(harmony_search_choose(&search,124,4,2)==4);
    assert(search.steady==0&&search.warmup==1);
    harmony_search_record(&search,100);
    for(int i=0;i<9;i++) {
        choice=harmony_search_choose(&search,124,4,2);
        assert(choice>=1&&choice<=4);
        harmony_search_record(&search,choice==2?10:30);
    }
    assert(harmony_search_choose(&search,124,4,2)==2);
    struct harmony_search noise={0};
    (void)harmony_search_choose(&noise,1,16,8);harmony_search_record(&noise,1000);
    for(int i=0;i<9;i++) {
        int n=harmony_search_choose(&noise,1,16,8);
        harmony_search_record(&noise,n==16?100:n==8?99:120);
    }
    assert(harmony_search_choose(&noise,1,16,8)==16);
    assert(harmony_thread_limit(&t,allowed,16,true)==16);
    assert(harmony_thread_limit(&t,allowed,16,false)==9);
    assert(harmony_thread_limit(&t,allowed,16,HARMONY_PHYSICAL)==10);
    assert(harmony_thread_limit(&t,allowed,8,HARMONY_PHYSICAL)==8);
    for(int i=8;i<20;i++)allowed[i]=false;
    assert(harmony_thread_limit(&t,allowed,16,true)==8);
    assert(harmony_thread_limit(&t,allowed,16,false)==4);
    assert(harmony_thread_limit(&t,allowed,16,HARMONY_PHYSICAL)==4);
    for(int i=1;i<8;i++)allowed[i]=false;
    assert(harmony_thread_limit(&t,allowed,16,false)==1);
    allowed[0]=false;
    assert(harmony_thread_limit(&t,allowed,16,true)==16);
    allowed[511]=true;t.sibling[511]=-1;t.capacity[511]=0;
    assert(harmony_thread_limit(&t,allowed,8,false)==1);
    for(int rows=1;rows<500;rows++) for(int threads=1;threads<24;threads++) {
        int chunk=harmony_chunk_size(64,rows,1,threads);
        assert(chunk>=2&&chunk<=64);
        int chunks=(rows+chunk-1)/chunk;
        int dr=(rows+chunks-1)/chunks;
        int hits[500]={0};
        for(int c=0;c<chunks;c++)for(int r=c*dr;r<(c+1)*dr&&r<rows;r++)hits[r]++;
        for(int r=0;r<rows;r++)assert(hits[r]==1);
    }
    assert(harmony_chunk_size(64,2048,1,16)==16);
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / 'test.c').write_text(source)
            for target in ([], ['-D_GNU_SOURCE', '-D__OHOS__', '-D__aarch64__']):
                subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', *target,
                                '-I', str(ROOT), str(root / 'test.c'), '-o', str(root / 'test')],
                               check=True, timeout=30)
                subprocess.run([str(root / 'test')], check=True, timeout=10)

    def test_pinned_adapter_is_idempotent(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('cpu_adapter', ROOT / 'harmonyos/tools/prepare_cpu_policy.py')
        assert spec is not None and spec.loader is not None
        adapter = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(adapter)
        files = ['ggml/src/ggml-cpu/ggml-cpu.c', 'ggml/src/ggml-cpu/repack.cpp', 'src/llama-context.cpp']
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            for file in files:
                p = root / file
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(subprocess.check_output(['git', 'show', 'HEAD:' + file], cwd=ROOT))
            adapter.prepare(root, ROOT / 'harmonyos')
            files.append('ggml/src/ggml-cpu/harmony-q5.h')
            before = [(root / file).read_bytes() for file in files]
            self.assertEqual(before, [(ROOT / file).read_bytes() for file in files])
            adapter.prepare(root, ROOT / 'harmonyos')
            self.assertEqual(before, [(root / file).read_bytes() for file in files])
