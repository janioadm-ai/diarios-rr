import pickle,collections,sqlite3,sys; sys.path.insert(0,'/home/claude/diarios-rr/scripts'); import releitura as R
# palavras muito comuns nos diários digitais (2010 a 2012)
c=collections.Counter()
for a in (2010,2011,2012):
    k=sqlite3.connect(f'file:/home/claude/bancos/acervo/{a}/doe-{a}.sqlite?mode=ro',uri=True)
    for (t,) in k.execute("select texto from conteudo"): c.update(R.sem_acento(w) for w in R.RX_LETRAS.findall(t or "") if len(w)>4)
s={w for w,n in c.items() if n>=300}|{'decreta','resolve','declara','resolvem','considerando'}; pickle.dump(s,open('/home/claude/leis/comuns.pkl','wb')); print(len(s),'decreta' in s,sorted(s)[:12])
