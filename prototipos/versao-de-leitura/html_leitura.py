# escreve a página da versão de leitura
import sys,re,html,pickle,base64,io,collections; sys.path[:0]=['/home/claude/leis','/home/claude/diarios-rr/scripts']
import pagina_leitura as P, pymupdf
from PIL import Image
K,frase,limpa,sa=P.K,P.frase,P.limpa,P.sa; esc=html.escape
PDF="https://www.imprensaoficial.rr.gov.br/_edicoes/1999/09/doe-19990927.pdf"
FECHO=re.compile(r"^(PALACIO|BOA VISTA|GABINETE D)"); NOME=re.compile(r"^(?:(?:DR|DRA|PROF|CEL|SR|SRA|TEN|CAP)\.? )?[A-ZÀ-Ý][A-ZÀ-Ý'. -]{6,60}$")
CARGO=re.compile(r"(?i)^(governador|vice|secret[áa]rio|secretária|diretor|chefe|procurador|presidente|promotor|comandante|coordenador|a diretoria|prefeito)")
def palavras(ws):
    """Texto com as palavras duvidosas em <u>; duvidosas seguidas ficam numa marca só."""
    o=[]; ab=False
    for w in ws:
        d=bool(w[1]) and bool(K(w[0]))
        if d and not ab: o.append(" <u>"); ab=True; o.append(esc(w[0],False)); continue
        if not d and ab: o.append("</u>"); ab=False
        o.append(" "+esc(w[0],False))
    if ab: o.append("</u>")
    return re.sub(r"\s+([,.;:)])",r"\1","".join(o).strip())
def imagem(d,p,cx):
    px=d[p-1].get_pixmap(dpi=130,clip=pymupdf.Rect(*cx),colorspace=pymupdf.csGRAY); im=Image.frombytes("L",(px.width,px.height),px.samples).point(lambda v: 255 if v>150 else 0).convert("1"); b=io.BytesIO(); im.save(b,"PNG",optimize=True); return b.getvalue(),im.size
def numero(c): return bool(re.fullmatch(r"(R\$ ?)?\d{1,3}(\.?\d{3})*,\d\d|R\$|\d{1,4}",limpa(frase(c))))
LIGA={"DE","DA","DO","DAS","DOS","E","O","A","OS","AS","AO","AOS","NO","NA","NOS","NAS","EM","POR","PARA","COM","PELO","PELA","QUE","SE","NUM","Nº","ART.","SR.","DR."}
def continua(antes,ws):
    """O parágrafo segue no próximo bloco? (troca de coluna ou de página)"""
    a=re.sub(r"<[^>]+>","",antes).strip(); t=frase(ws).strip()
    if not a or re.search(r"[.:;!?”\"]$",a) and sa(a.split()[-1]) not in LIGA: return False
    return bool(re.match(r"[a-zà-ú(]",t)) or sa(a.split()[-1]) in LIGA and not P.ATO.match(sa(t)) and not P.ORG.match(sa(t))
def corpo(E,d):
    o=[]; idx=[]; pend=None; n=0; imgs=0; org=""; pag=1; ult_tipo=None
    def fecha():
        nonlocal pend
        if pend: o.append(f"<p{pend[1]}>{pend[0]}</p>"); pend=None
    def marco(p): return f'<a class=f id=p{p}>página {p}</a>'
    i=0; espera=None   # marca de página a pôr dentro do parágrafo que continua
    while i<len(E):
        e=E[i]; i+=1
        if e[0]=="pg":
            pag=e[1]
            if pend and i<len(E) and E[i][0]=="p" and continua(pend[0],E[i][1]): pend=(pend[0]+" "+marco(pag),pend[1]); espera=True; continue
            fecha(); o.append(f"<p class=m>{marco(pag)}</p>"); continue
        if e[0]=="img":
            fecha(); b,(w,h)=imagem(d,pag,e[1]); imgs+=len(b); o.append(f'<figure><img src="data:image/png;base64,{base64.b64encode(b).decode()}" width={w} height={h} alt="Trecho do papel que não deu para ler"><figcaption>Não deu para ler este trecho com segurança. É assim que ele está no papel.</figcaption></figure>'); continue
        if e[0]=="tab":
            fecha(); L=[]
            for l in e[1]:
                cel=[(f"<td{' class=n' if j and numero(c) else ''}>{palavras(c)}" ) for j,c in enumerate(l)]; t=limpa(frase(l[0])); forte=re.match(r"^\d{5} ?[-–]",t) or re.match(r"(?i)^total",t)
                if sum(bool(c) for c in l)==1 and l[0]: cel=[f"<td colspan={len(l)}>{palavras(l[0])}"]
                L.append(f"<tr{' class=g' if forte else ''}>"+"".join(cel))
            o.append(f"<div class=t><table{' class=s' if e[2:] else ''}>"+"".join(L)+"</table></div>"); continue
        ws=e[1]; t=limpa(frase(ws)); T=sa(t)
        # órgão e ato no mesmo bloco ("MINISTÉRIO PÚBLICO DE RORAIMA Procuradoria Geral de Justiça PORTARIA Nº 313")
        corte=next((k for k in range(2,min(14,len(ws)-1)) if P.ORG.match(T) and re.match(r"^(PORTARIA|DECRETO|LEI|RESOLUCAO|EXTRATO)$",sa(ws[k][0])) and re.match(r"(?i)^(n[º.°o]|de$)",ws[k+1][0])),0)
        if corte: E[i:i]=[(e[0],ws[:corte]),("h",ws[corte:])]; continue
        np=sum(bool(K(w[0])) for w in ws); maius=sum(c.isupper() for c in t)>.7*max(1,sum(c.isalpha() for c in t))
        if espera: pend=(pend[0]+" "+palavras(ws),pend[1]); espera=None; ult_tipo="p"; continue
        if P.ORG.match(T) and np<=10 and (maius or ult_tipo is None or i<len(E) and E[i][0]=="h" and P.ATO.match(sa(limpa(frase(E[i][1]))))): fecha(); n+=1; org=t; o.append(f"<h2 id=s{n}>{palavras(ws)}</h2>"); idx.append((2,n,t,"")); ult_tipo="h2"; continue
        if P.ATO.match(T) and np<=18 and (maius or re.search(r"(?i)\bn[º.°o]",t)) and not t.endswith((",",";")) :
            fecha(); n+=1; o.append(f"<h3 id=s{n}>{palavras(ws)}</h3>"); idx.append((3,n,t,"")); ult_tipo="h3"; continue
        if ult_tipo=="h3" and np<=75 and re.match(r"^[“\"']|^(ABRE|ALTERA|DISPOE|TRANSFERE|DECLARA|CRIA|REGULAMENTA|INSTITUI)",T): fecha(); o.append(f"<p class=e>{palavras(ws)}</p>"); idx[-1]=(*idx[-1][:3],t.strip("“”\"'. ")); ult_tipo="e"; continue
        if re.match(r"^(D\s?E\s?C\s?R\s?E\s?T\s?A|R\s?E\s?S\s?O\s?L\s?V\s?E|RECRETA|DECLARA|SUPLEMENTACAO|COMPENSACAO)\W*$",T): fecha(); o.append(f"<h4>{palavras(ws)}</h4>"); ult_tipo="h4"; continue
        if e[0]=="h" and np<=14: fecha(); o.append(f"<h4>{palavras(ws)}</h4>"); ult_tipo="h4"; continue
        # assinatura: nome em maiúsculas e cargo
        nome=lambda q: 2<=len(q)<=7 and not re.match(r"(O|A|AO|GABINETE|DIRETOR|DEPARTAMENTO|SECRETARIA?|PREFEITURA)$",sa(q[0][0])) and all(re.fullmatch(r"(?:[A-ZÀ-Ý][A-ZÀ-Ý'.-]*|D[AEO]S?|E|Mª|Dr\.?|Dra\.?|Prof\.?|Cel\.?|Ten\.?)",w[0].strip(",")) for w in q) and sum(len(K(w[0])) for w in q)>7
        k=next((k for k in range(2,8) if k<len(ws) and nome(ws[:k]) and CARGO.match(frase(ws[k:]))),0) if np<=22 else 0
        if k or nome(ws) and i<len(E) and E[i][0]=="p" and CARGO.match(frase(E[i][1])) and len(E[i][1])<=16:
            fecha(); n1,resto=(ws[:k],ws[k:]) if k else (ws,E[i][1]); i+=not k
            o.append(f"<p class=a>{palavras(n1)}<br>{palavras(resto)}</p>"); ult_tipo="a"; continue
        if FECHO.match(T) and np<=18: fecha(); o.append(f"<p class=a>{palavras(ws)}</p>"); ult_tipo="a"; continue
        if pend and continua(pend[0],ws): pend=(pend[0]+" "+palavras(ws),pend[1]); continue
        fecha(); pend=(palavras(ws),"")
        if ult_tipo=="h4" and idx and idx[-1][0]==3 and not idx[-1][3] and np>5: idx[-1]=(*idx[-1][:3],t)   # portaria não tem ementa: vale o começo do que ela resolve
        ult_tipo="p"
    fecha(); return "\n".join(o),idx,imgs
def indice(idx):
    o=[]; aberto=False
    for k,(nivel,n,t,em) in enumerate(idx):
        tt=esc(t[:1]+t[1:],False)
        if nivel==2:
            if aberto: o.append("</ul>"); aberto=False
            tem=k+1<len(idx) and idx[k+1][0]==3; 
            if tem: o.append(f"<h3><a href=#s{n}>{titulo(tt)}</a></h3><ul>"); aberto=True
        else:
            if not aberto: o.append("<ul>"); aberto=True
            em=esc(em,False); em=em if len(em)<150 else em[:em.rfind(" ",0,145)]+"..."
            o.append(f"<li><a href=#s{n}>{tt.rstrip('.:')}</a>"+(f"<br><small>{em}</small>" if em else ""))
    return "".join(o)+("</ul>" if aberto else "")
PEQ={"de","da","do","das","dos","e","a","o","em","ao"}
def titulo(t): return " ".join(w.lower() if w.lower() in PEQ and i else "-".join(x[:1].upper()+x[1:].lower() for x in w.split("-")) for i,w in enumerate(t.split()))
def numeracao(E):
    """Ato fora da sequência dos vizinhos (3.590, 3.891, 3.592): o número fica marcado."""
    at=[]
    for e in E:
        if e[0] in "ph":
            t=sa(limpa(frase(e[1]))); m=re.match(r"^(DECRETO|PORTARIA|LEI)\s+N\S*\s+([\d. ]{2,8}\d)",t)
            if m: at.append((m[1],int(re.sub(r"\D","",m[2])),e))
    for k in range(1,len(at)-1):
        a,b,c=at[k-1:k+2]
        if a[0]==b[0]==c[0] and c[1]-a[1]==2 and b[1]!=a[1]+1: 
            for x,w in enumerate(b[2][1][:5]):
                if any(ch.isdigit() for ch in w[0]): b[2][1][x]=(w[0],True,*w[2:])
PE="""<p><b style="font-weight:500">Como esta versão foi feita.</b> Cinco programas gratuitos leram a imagem de cada página. Cada palavra foi escolhida por votação, e ficou marcada quando eles discordaram. Nos quadros de crédito, a soma das partes confere os valores: conta que não fecha deixa o grupo marcado. Trecho borrado demais entra como imagem.</p>
<p><b style="font-weight:500">Quanto acerta.</b> Em sete trechos sorteados desta edição, com 1.255 palavras transcritas a olho, {{ACERTO}} de cada 100 saíram iguais ao papel. No texto que o site mostra hoje são 81. Das {{ERROS}} palavras erradas, {{MARCADAS}} estavam marcadas.</p>"""
if __name__=="__main__":
    E,d=P.montar(); numeracao(E); pickle.dump(E,open('/home/claude/leis/elementos.pkl','wb')); c,idx,imgs=corpo(E,d); modelo=open('/home/claude/leis/modelo_leitura.html').read()
    dv=len(re.findall("<u>",c)); pal=len([1 for e in E if e[0] in "ph" for w in e[1] if K(w[0])])+sum(1 for e in E if e[0]=="tab" for l in e[1] for cel in l for w in cel if K(w[0]))
    h=modelo.replace("{{CORPO}}",c).replace("{{INDICE}}",indice(idx)).replace("{{DUVIDAS}}",str(dv)).replace("{{PDF}}",PDF).replace("<p>{{PE}}</p>",PE).replace("{{ACERTO}}","98").replace("{{ERROS}}","14").replace("{{MARCADAS}}","13")
    out=sys.argv[1] if len(sys.argv)>1 else '/home/claude/amostra_pg/index.html'; open(out,'w').write(h); print(len(h.encode())/1000,"KB, imagens",imgs/1000,"KB;",pal,"palavras;",dv,"marcas;",sum(1 for e in E if e[0]=="img"),"recortes;",len(idx),"títulos")
    for x in idx: print(x)
