# baixa do acervo (releases do projeto) o PDF de uma edição e desenha a página pedida
import subprocess,sys,json,os
from pathlib import Path
P=Path('/home/claude/leis/pdf'); P.mkdir(exist_ok=True); IDX={}
def indice(ano):
    f=P/f"assets-{ano}.json"
    if not f.exists():
        rid=subprocess.run(["gh","api",f"repos/janioadm-ai/diarios-rr/releases/tags/acervo-{ano}","--jq",".id"],capture_output=True,text=True,check=True).stdout.strip()
        out=subprocess.run(["gh","api",f"repos/janioadm-ai/diarios-rr/releases/{rid}/assets?per_page=100","--paginate","--jq",".[]|[.name,.id,.size]|@tsv"],capture_output=True,text=True,check=True).stdout
        f.write_text(json.dumps({l.split("\t")[0]:[int(l.split("\t")[1]),int(l.split("\t")[2])] for l in out.splitlines()}))
    return json.loads(f.read_text())
def pdf(data,arquivo=None):
    a,m,d=data.split("-"); nome=arquivo or f"DOE_{d}-{m}-{a}.pdf"; f=P/nome
    if not f.exists():
        i=indice(a).get(nome)
        if not i: return None
        with open(f,"wb") as h: subprocess.run(["gh","api",f"repos/janioadm-ai/diarios-rr/releases/assets/{i[0]}","-H","Accept: application/octet-stream"],stdout=h,check=True)
    return f
def pagina(data,pag,zoom=1.6,saida=None):
    import pymupdf
    f=pdf(data); doc=pymupdf.open(f); s=saida or str(P/f"{data}_p{pag}.png"); doc[pag-1].get_pixmap(matrix=pymupdf.Matrix(zoom,zoom)).save(s); return s
if __name__=="__main__": print(pagina(sys.argv[1],int(sys.argv[2])))
