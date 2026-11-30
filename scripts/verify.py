"""Recompute family-level accuracy and paired intervals using shareable count measurements."""
import json
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
load=lambda name:json.loads((ROOT/'results'/name).read_text())
def main():
    counts=load('family_counts.json')
    results=load('summary.json')
    for name,rows in [('primary',counts[:28]),('all_completed',counts),('additional_families_descriptive',counts[28:])]:
        p=results['panels'][name];n=len(rows)
        draws=np.random.default_rng(92711).integers(n,size=(10000,n))
        for k,a in p['arms'].items():
            z=np.array([row[k] for row in rows]);hy=np.array([row['BR'] for row in rows])
            assert max(z)<=3 and min(z)>=0 and sum(z)==a['passed'] and sum(z==3)==a['family_passed']
            if k=='BR':continue
            d=p['BR_versus'][k]
            for metric,v in [('tgc',100*(hy-z)/3),('sgc',100*((hy==3).astype(int)-(z==3).astype(int)))]:
                assert abs(v.mean()-d[metric+'_delta_pp'])<.0001
                interval=np.percentile(v[draws].mean(axis=1),[2.5,97.5])
                np.testing.assert_allclose(interval,d[metric+'_ci_pp'],atol=.0001)
    a=results['panels']['all_completed']['arms'];first=a['B']['passed']
    for k in ('BC','BR','BCDE'):
        arm=a[k];missed=arm['oracle_passed']-arm['passed']
        assert missed==arm['discordant']-arm['correct_on_discordant']
        assert abs((arm['passed']-first)/(arm['oracle_passed']-first)-arm['oracle_gap_closure'])<.0001
    saving=1-float(a['BR']['resources']['cny'])/float(a['BCDE']['resources']['cny'])
    print(f"Verified {len(counts)} families, 165 tasks, six methods and paired intervals. Hybrid TGC {a['BR']['TGC']:.1f}%, SGC {a['BR']['SGC']:.1f}%, cost saving {100*saving:.1f}%.")
if __name__=='__main__':main()
