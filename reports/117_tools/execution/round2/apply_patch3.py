# part 3 (the rest of the registrations; apply_patch2.py stopped at install_units.sh because START_ONCE does not end with v7f)
R='/private/tmp/claude-501/s/439239089489/scratchpad/debate/execution/round2/v8repo/'
def rd(p): return open(R+p).read()
def wr(p,s): open(R+p,'w').write(s)
def sub(path, old, new, count=1):
    s=rd(path); assert s.count(old)==count, (path, old[:70], s.count(old)); wr(path, s.replace(old,new))
lines=rd('deploy/install_units.sh').split('\n'); n=0
for i,l in enumerate(lines):
    if 'pmbot-maker-v7f' in l and 'pmbot-maker-v8' not in l:
        assert l.count('pmbot-maker-v7f')==1; lines[i]=l.replace('pmbot-maker-v7f','pmbot-maker-v7f pmbot-maker-v8'); n+=1
assert n==2, n
wr('deploy/install_units.sh','\n'.join(lines))
sub('pmbot/ops.py','"pmbot-maker-v7f",','"pmbot-maker-v7f", "pmbot-maker-v8",')
sub('pmbot/notify.py','''"минимум 5 / 7 / 9 ц; честная бумага (paper, отчёт 115)"),
''','''"минимум 5 / 7 / 9 ц; честная бумага (paper, отчёт 115)"),
    "pmbot-maker-v8": ("🏦", "Мейкер v8 лесенка: шлюз по разрыву, защита ленты · 5 мин", "лесенка v7, но заявки только там, где справедливая цена и mid стакана расходятся "
                       "не меньше чем на 4 ц; снимает всё, пока лента Binance опаздывает; отмена в своей задаче; честная бумага (paper, отчёт 117)"),
''')
sub('pmbot/notify.py','"pmbot-maker-v7", "pmbot-maker-v7e", "pmbot-maker-v7f")','"pmbot-maker-v7", "pmbot-maker-v7e", "pmbot-maker-v7f", "pmbot-maker-v8")')
sub('tests/test_ops.py','"pmbot-maker-v7e", "pmbot-maker-v7f"}   # 4 Dec','"pmbot-maker-v7e", "pmbot-maker-v7f", "pmbot-maker-v8"}   # 5 Dec (reports/117): v8 = v7 + gap gate + feed guard (paper); 4 Dec')
print('patch3 ok')
