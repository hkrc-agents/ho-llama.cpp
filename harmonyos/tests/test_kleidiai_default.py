"""Check the actual standalone ggml CMake defaults for each HarmonyOS ABI."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class ReleaseFlags(unittest.TestCase):
    def test_shared_cpu_contract(self):
        spec = importlib.util.spec_from_file_location('policy', ROOT / 'harmonyos/tools/prepare_cpu_policy.py')
        policy = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(policy)
        for arch, disable, expected in (('arm64', False, 'ON'), ('arm64', True, 'OFF'),
                                        ('x86_64', False, 'OFF')):
            with self.subTest(arch=arch, disable=disable):
                flags = policy.cpu_release_flags(arch, disable)
                self.assertIn(f'-DGGML_CPU_KLEIDIAI={expected}', flags)
                self.assertIn(f'-DGGML_OHOS_KLEIDIAI_BF16_ONLY={expected}', flags)
                for option in ('GGML_NATIVE=OFF', 'GGML_BLAS=OFF', 'GGML_OPENMP=OFF',
                               'GGML_CPU_REPACK=ON', 'GGML_BACKEND_DL=OFF'):
                    self.assertIn('-D' + option, flags)


@unittest.skipUnless(os.environ.get('HARMONY_NATIVE_SDK'), 'HarmonyOS native SDK required')
class KleidiAIDefault(unittest.TestCase):
    def configure(self, abi, *, disable=False):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            # This test inspects the generated build graph. A local dependency
            # target suffices and keeps configuration independent of the network.
            dependency = work / 'kleidiai'
            dependency.mkdir()
            (dependency / 'stub.c').touch()
            (dependency / 'CMakeLists.txt').write_text('add_library(kleidiai STATIC stub.c)\n')
            build = work / 'build'
            sdk = Path(os.environ['HARMONY_NATIVE_SDK'])
            args = ['cmake', '-S', str(ROOT), '-B', str(build),
                    f'-DCMAKE_TOOLCHAIN_FILE={sdk}/build/cmake/ohos.toolchain.cmake',
                    f'-DOHOS_ARCH={abi}', '-DBUILD_SHARED_LIBS=OFF', '-DGGML_NATIVE=OFF',
                    '-DLLAMA_BUILD_TOOLS=OFF', '-DLLAMA_BUILD_EXAMPLES=OFF', '-DLLAMA_BUILD_TESTS=OFF',
                    '-DLLAMA_BUILD_SERVER=OFF', '-DLLAMA_BUILD_APP=OFF', '-DGGML_OPENMP=OFF',
                    '-DCMAKE_EXPORT_COMPILE_COMMANDS=ON', f'-DFETCHCONTENT_SOURCE_DIR_KLEIDIAI={dependency}']
            if disable:
                args.append('-DGGML_CPU_KLEIDIAI=OFF')
            result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            self.assertEqual(result.returncode, 0, result.stdout)
            cache = (build / 'CMakeCache.txt').read_text().splitlines()
            commands = json.loads((build / 'compile_commands.json').read_text())
            return cache, [row['command'] for row in commands if row['file'].endswith('/kleidiai.cpp')]

    def test_arm64_both_modules_enable_only_bf16(self):
        cache, commands = self.configure('arm64-v8a')
        self.assertIn('GGML_CPU_KLEIDIAI:BOOL=ON', cache)
        self.assertEqual(len(commands), 2)
        for variant in ('portable', 'tuned'):
            command, = [cmd for cmd in commands if f'ggml-ohos-{variant}.dir' in cmd]
            self.assertIn('-DGGML_OHOS_KLEIDIAI_BF16_ONLY', command)
            self.assertIn('-DGGML_USE_CPU_KLEIDIAI', command)

    def test_arm64_opt_out(self):
        cache, commands = self.configure('arm64-v8a', disable=True)
        self.assertIn('GGML_CPU_KLEIDIAI:BOOL=OFF', cache)
        self.assertEqual(commands, [])

    def test_x86_default(self):
        cache, commands = self.configure('x86_64')
        self.assertIn('GGML_CPU_KLEIDIAI:BOOL=OFF', cache)
        self.assertEqual(commands, [])
