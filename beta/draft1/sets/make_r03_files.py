"""Write one CSV and one HTML per question set. Usage: make_r03_files.py <branches_dir> <out_dir>"""
import json, glob, os, sys, csv, html
src, out = sys.argv[1], sys.argv[2]
os.makedirs(os.path.join(out, 'csv'), exist_ok=True); os.makedirs(os.path.join(out, 'html'), exist_ok=True)
COLS = ['set_id','sector','career_stage','region','set_version','position','question_id','dimension','subtopic','question_text',
        'option_A','option_B','option_C','option_D','correct_letter','hint','hint_links','source','review_status','variant_sha','question_hash']
CSS = ('body{font:15px/1.5 Georgia,serif;max-width:50rem;margin:2rem auto;padding:0 1rem;color:#111}h1{font-size:1.4rem}'
       '.meta{background:#f3f3f3;padding:.6rem 1rem;border:1px solid #ccc}.q{margin:1.4rem 0;page-break-inside:avoid;border-top:1px solid #bbb;padding-top:.8rem}'
       '.opt{margin:.2rem 0 .2rem 1rem}.key{font-weight:bold}.hint{margin-top:.5rem;font-size:.95em}.small{color:#555;font-size:.85em}')
for f in sorted(glob.glob(os.path.join(src, '*.json'))):
    d = json.load(open(f, encoding='utf-8')); name = os.path.splitext(os.path.basename(f))[0]
    with open(os.path.join(out, 'csv', name + '.csv'), 'w', encoding='utf-8-sig', newline='') as fh:
        w = csv.writer(fh); w.writerow(COLS)
        for i, q in enumerate(d['questions'], 1):
            o = q['options']
            w.writerow([d['branch_id'], d['persona'], d['career_stage'], d['region'], d['version'], i, q['id'], q['dimension'], q['subtopic'], q['stem'],
                        o.get('A',''), o.get('B',''), o.get('C',''), o.get('D',''), q['answer'], q['explanation'], q['resource_url'], q['source'], q['review_status'], q['variant_sha'], q['qhash']])
    e = html.escape
    p = ['<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>%s</title><style>%s</style></head><body>' % (e(name), CSS),
         '<h1>Study guide: %s</h1><div class="meta">Set: %s<br>Sector: %s &middot; Career stage: %s &middot; Region: %s<br>Version: %s &middot; Questions: %d<br>Confidential: ISSIP\'s question bank, for ISSIP and the capstone team only.</div>'
         % (e(name), e(d['branch_id']), e(d['persona']), e(d['career_stage']), e(d['region']), e(d['version']), len(d['questions']))]
    for i, q in enumerate(d['questions'], 1):
        p.append('<div class="q"><div><b>%d.</b> <span class="small">%s &middot; %s &middot; %s</span></div><p>%s</p>' % (i, e(q['id']), e(q['dimension']), e(q['subtopic']), e(q['stem'])))
        for L in sorted(q['options']):
            p.append('<div class="opt%s">%s. %s</div>' % (' key' if L == q['answer'] else '', L, e(q['options'][L])))
        p.append('<div class="key">Correct answer: %s</div><div class="hint">Hint: %s<br>Link: %s</div></div>' % (e(q['answer']), e(q['explanation']), e(q['resource_url'])))
    p.append('</body></html>')
    with open(os.path.join(out, 'html', name + '.html'), 'w', encoding='utf-8', newline='\n') as fh: fh.write('\n'.join(p))
print('done')
