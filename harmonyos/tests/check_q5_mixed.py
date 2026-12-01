"""Device regression for per-tensor Q5 dispatch in mixed Q4_K_M GGUFs.

Instrument a disposable copy of ggml-cpu.c, build its tuned backend and run
pp512 with stderr captured. Check that trace against the actual GGUF tensors.
The diagnostic is absent from the release build.
"""
import argparse
from collections import Counter
from pathlib import Path
import json
import re
import sys


def instrument(source, destination):
    if source.resolve() == destination.resolve():
        raise ValueError('Choose a separate diagnostic source file')
    text = source.read_text()
    if source.name == 'repack.cpp':
        call = 'gemm<BLOC_TYPE, INTER_SIZE, NB_COLS, PARAM_TYPE>(ne00,'
        if text.count(call) != 1:
            raise ValueError('Expected one compact GEMM dispatch')
        marker = ('if (src0_start == 0 && src1_start == 0 && src0->type == GGML_TYPE_Q5_K) {\n'
                  '                fprintf(stderr, "Q5_REPACK Q5_K %s\\n", src0->name);\n'
                  '            }\n            ')
        destination.write_text(text.replace(call, marker + call))
        return
    for variant in (0, 1):
        symbol = 'q5_gemm_4x8(weights, nb01, acts, src1_col_stride, output, nb1, ne00 / QK5_' + str(variant)
        if text.count(symbol) != 1:
            raise ValueError('Expected one kernel call for Q5_' + str(variant))
        marker = ('if (row == 0 && token == 0) {\n'
                  '                        fprintf(stderr, "Q5_I8MM Q5_' + str(variant) + ' %s\\n", src0->name);\n'
                  '                    }\n                    ')
        text = text.replace(symbol, marker + symbol)
    destination.write_text(text)


def check(model_path, stderr, negative, required):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'gguf-py'))
    from gguf import GGUFReader, LlamaFileType

    model = GGUFReader(model_path)
    file_type = LlamaFileType(model.fields['general.file_type'].contents())
    if file_type != LlamaFileType.MOSTLY_Q4_K_M:
        raise ValueError(f'Expected a Q4_K_M fixture, found {file_type.name}')
    tensors = {t.name: t.tensor_type.name for t in model.tensors}
    receipt = json.loads((stderr.parent / 'Result.json').read_text())
    modules = [json.loads(line) for line in (stderr.parent / 'Native.ndjson').read_text().splitlines()]
    if not (receipt['complete'] and receipt['case']['model'] == model_path.name
            and any(b['n_prompt'] == 512 for b in receipt['benchmark'])
            and any(m.get('tuned_mapped') == 1 and m.get('portable_mapped') == 0 for m in modules)):
        raise ValueError('Expected a completed pp512 on the tuned backend with this model')
    trace = stderr.read_text()
    rows = re.findall(r'^Q5_I8MM (Q5_[01]) (\S+)$', trace, re.MULTILINE)
    rows.extend(re.findall(r'^Q5_REPACK (Q5_K) (\S+)$', trace, re.MULTILINE))
    eligible = {name for name, kind in tensors.items() if kind in ('Q5_0', 'Q5_1', 'Q5_K')}
    if negative:
        if eligible or rows:
            raise ValueError('Negative control must contain no Q5 weights and produce no Q5 hits')
    elif not eligible or not rows or not required:
        raise ValueError('Positive control requires Q5 weights, observed I8MM calls and required tensor names')
    hits = set()
    for kind, name in rows:
        if name == 'output.weight' and name not in tensors:
            name = 'token_embd.weight'  # GGUF tied output projection
        if tensors.get(name) != kind:
            raise ValueError(f'{name}: GGUF has {tensors.get(name)}, runtime dispatched {kind}')
        hits.add(name)
    if not set(required) <= hits:
        raise ValueError(f'Required weights missing from trace: {sorted(set(required) - hits)}')
    return dict(file_type=file_type.name, inventory=dict(Counter(tensors.values())),
                unique_q5_weights_seen=len(hits), weights_seen=sorted(hits))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    trace = sub.add_parser('instrument')
    trace.add_argument('source', type=Path)
    trace.add_argument('destination', type=Path)
    verify = sub.add_parser('check')
    verify.add_argument('model', type=Path)
    verify.add_argument('stderr', type=Path)
    verify.add_argument('--negative', action='store_true')
    verify.add_argument('--require', action='append', default=[], metavar='TENSOR')
    args = parser.parse_args()
    if args.action == 'instrument':
        instrument(args.source, args.destination)
    else:
        print(json.dumps(check(args.model, args.stderr, args.negative, args.require), indent=2))
