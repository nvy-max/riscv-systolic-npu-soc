"""Decode raw RAM traces. Fail on any skipped batch, stage or mismatched bit."""
import csv
import json
from pathlib import Path
import struct

BUILD = Path(__file__).resolve().parent / 'build'
F_MHZ = 444.54
PAGE = 72
NAMES = ['engine', 'batch', 'first', 'cycles', 'input', 'fc1', 'hidden', 'fc2', 'classify',
         'mac', 'dma', 'overlap', 'beats', 'sleep', 'irq', 'prefetch']


def require(ok, why):
    if not ok:
        raise ValueError(why)


def decode(words):
    require(len(words) == 60, 'Expected 60 RAM words per image')
    raw = struct.pack('<60I', *(int(s, 16) for s in words))
    return dict(hidden32=struct.unpack_from('<32i', raw), hidden8=struct.unpack_from('32b', raw, 128),
                logits32=struct.unpack_from('<16i', raw, 160), logits8=struct.unpack_from('16b', raw, 224))


def compare(outputs, ref, label):
    for key in ('hidden32', 'hidden8', 'logits32', 'logits8'):
        require(len(outputs[key]) == len(ref[key]), 'shape mismatch')
        for lane, (got, expect) in enumerate(zip(outputs[key], ref[key])):
            require(got == expect, f"{label} dataset_id={ref['dataset_id']} "
                    f"{key}[{lane}] expected={expect} actual={got}")
    for key, pred in [('logits32', 'pred'), ('logits8', 'pred8')]:
        choose = max(range(10), key=ref[key].__getitem__)
        require(outputs[pred] == choose, f'{label} {pred} expected={choose} actual={outputs[pred]}')


def read_page(engine, page, golden):
    name = ('cpu','npu')[engine]
    log = BUILD/f'{name}{page}/soc.log'
    lines = iter(log.read_text().splitlines())
    records, predictions = [], []
    for batch in (1, 8):
        for first in range(0, PAGE, batch):
            line = next(lines).split()
            require(line[0]=='BATCH' and len(line)==len(NAMES)+1, f'Malformed {log}')
            b = dict(zip(NAMES, map(int,line[1:])))
            require((b['engine'],b['batch'],b['first']) == (engine,batch,first), f'Order in {log}')
            require(sum(b[k] for k in NAMES[4:9]) == b['cycles'] and min(b[k] for k in NAMES[4:9])>0,
                    'Invalid cycle split')
            require((b['irq'],b['mac'],b['beats']) == (20*engine,880*engine,3840*engine),
                    f'Hardware counters in {log}')
            b['first'] += PAGE*page
            b['engine'] = name
            b['exposed_dma'] = b['dma'] - b['overlap']
            b['linear_cpu'] = b['fc1'] + b['fc2'] - b['mac'] - b['exposed_dma']
            require(0 <= b['prefetch'] <= b['overlap'] <= b['mac'] and b['linear_cpu'] > 0,
                    'Invalid overlap')
            records.append(b)
            for r in range(batch):
                x = next(lines).split()
                require(x[0]=='OUTPUT' and int(x[1])==first+r, 'Missing or repeated image')
                got = dict(pred=int(x[2]), pred8=int(x[3]), **decode(x[4:]))
                index = b['first']+r
                expected = golden[index]
                compare(got, expected, f'{name} B={batch} sample={index}')
                predictions.append(dict(engine=name, batch=batch, index=index,
                                        dataset_id=expected['dataset_id'], true=expected['true'],
                                        pred=got['pred'], pred8=got['pred8']))
    tail = list(lines)
    require(tail[0]==f'DIGIT_SOC_PASS engine={engine} batches={len(records)}' and
            all(not s.startswith(('BATCH','OUTPUT','DIGIT_SOC_PASS')) for s in tail[1:]), 'Missing PASS')
    return records, predictions


def write(name, rows):
    with (BUILD/name).open('w',newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


def main():
    golden = [json.loads(s) for s in (BUILD/'golden.jsonl').read_text().splitlines()]
    require([r['index'] for r in golden]==list(range(360)) and
            len({r['dataset_id'] for r in golden})==360, 'Invalid test set')
    batches, preds = [], []
    for page in range(5):
        for engine in (0,1):
            b, p = read_page(engine,page,golden)
            batches.extend(b)
            preds.extend(p)
    results = []
    for batch in (1,8):
        for engine in ('cpu','npu'):
            b = [x for x in batches if (x['engine'],x['batch'])==(engine,batch)]
            p = [x for x in preds if (x['engine'],x['batch'])==(engine,batch)]
            require(len(b)*batch == len(p) == 360, 'Invalid sample count')
            correct = sum(x['pred']==x['true'] for x in p)
            correct8 = sum(x['pred8']==x['true'] for x in p)
            require(min(correct,correct8)*100>92*len(p), 'Accuracy below target')
            total = sum(x['cycles'] for x in b)
            if engine == 'cpu':
                baseline = total
            per_image = total / len(p)
            avg = {k: round(sum(x[k] for x in b)/len(p),6) for k in
                   NAMES[4:]+['exposed_dma','linear_cpu']}
            result = dict(engine=engine, batch=batch, images=len(p), correct=correct,
                          correct8=correct8, total_cycles=total, cycles_per_image=round(per_image,6),
                          cycles_per_batch=round(total/len(b),6), speedup=round(baseline/total,6),
                          MHz=F_MHZ, fps=round(F_MHZ*1e6/per_image,4),
                          us_per_image=round(per_image/F_MHZ,6),
                          batch_latency_us=round(batch*per_image/F_MHZ,6), **avg)
            results.append(result)
            print('INFERENCE_PASS',engine,'B',batch,'correct',correct,'total',total,
                  'per_image',result['cycles_per_image'],'speedup',result['speedup'],'fps',result['fps'])
    # Negative test exercises the same comparison code, without changing RAM or the golden file.
    bad = dict(golden[0], logits32=list(golden[0]['logits32']))
    bad['logits32'][0] ^= 1
    try:
        compare(bad, golden[0], 'negative-test')
    except ValueError as error:
        require('logits32[0]' in str(error), 'Wrong failure signature')
    else:
        raise ValueError('One-bit error missed')
    write('batches.csv',batches)
    write('predictions.csv',preds)
    write('summary.csv',results)
    print('BIT_EXACT_PASS images=360 runs=1440 logits32=23040 logits8=23040 '
          'hidden32=46080 hidden8=46080 negative_test=PASS')


if __name__ == '__main__':
    main()
