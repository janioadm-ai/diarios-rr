# monta a versão de leitura da edição de amostra a partir das leituras: {página: [blocos]}
import sys,json,pickle,collections; sys.path[:0]=['/home/claude/leis','/home/claude/diarios-rr/scripts']
import montagem2 as M, amostra_ped as AP, releitura as R, am_mede as A
X,Y,LA,AL,TXT=R.X,R.Y,R.LA,R.AL,R.TXT
REG={r["p"]:r for r in map(json.loads,open('/home/claude/leis/amostra_leituras.jsonl'))}
PED={r["p"]:r["c"] for r in json.load(open('/home/claude/prova-novo/prova/amostra.json'))}
IA={a:{r["p"]:r["q"] for r in map(json.loads,open(f'/home/claude/leis/res4/{f}.jsonl'))} for a,f in (("L2","lighton2"),("L3","lighton3"),("GLM","glm_ocr"))}
# páginas 3, 4 e 5 com o corte novo (coluna da esquerda até o valor)
IA2={a:{r["p"]:r["q"] for r in map(json.loads,open(f'/home/claude/leis/res5/{f}.jsonl'))} for a,f in (("L2","lighton2"),("L3","lighton3"),("GLM","glm_ocr"))}
def cortes(p):
    if p in IA2["L2"]:
        import ped2, calha2
        ps=[w for l in AP.linhas_da(REG[p]) for w in l]; return *ped2.pedacos(REG[p],calha2.margem(ps,*REG[p]["m"])[0]),IA2
    lin=AP.linhas_da(REG[p]); return lin,AP.pedacos(lin,medida=REG[p]["m"]),IA
def combinada(reg):
    R.VOTO["antiga"]=.3; R.GRAFIA["antiga"]=.3
    return R.montar(R.combinar(reg["l"]),*reg["m"])
def pagina(p,quais=("L2","L3","GLM")):
    reg=REG[p]; lin,ped,IA=cortes(p); assert all(len(ped)==len(IA[a][p]) for a in quais),(p,len(ped)); fora=[]
    for k,q in enumerate(ped):
        x0,y0,x1,y1=[v*10 for v in q["r"]]; dentro=lambda w: x0<=w[X]+w[LA]/2<=x1 and y0<=w[Y]+w[AL]/2<=y1
        lt=[lin[j] for j in q["g"]]; rap={a:[w for w in v if dentro(w)] for a,v in reg["l"].items()}
        f,nt,b=M.montar(lt,rap,{a:(IA[a][p][k]["t"],IA[a][p][k]["fim"]=="length") for a in quais if IA[a][p][k]["t"].strip()})
        fora.append({"k":k,"r":q["r"],"b":f,"lt":lt,"notas":nt,"base":b})
    return fora
def texto_pedaco(z): return M.texto(z["b"]) if z["b"] else "\n".join(" ".join(w[TXT] for w in l) for l in z["lt"])
if __name__=="__main__":
    V={p:pagina(p) for p in sorted(REG)}; pickle.dump(V,open('/home/claude/leis/versao.pkl','wb'))
    T={p:"\n".join(map(texto_pedaco,v)) for p,v in V.items()}; print("VERSÃO ",A.medir(T,True))
    rap={p:"\n".join(" ".join(w[TXT] for w in l) for l in AP.linhas_da(r)) for p,r in REG.items()}; print("só rápidos",A.medir(rap))
    for a in IA: print(a,A.medir({p:"\n".join("\n".join("\t".join(" ".join(c) for c in cs) for _,cs in M.blocos(q["t"])) for q in v) for p,v in IA[a].items()}))
    for p,v in V.items(): print(p,[(z["k"],z["base"][0] if z["b"] else "RÁPIDA",{a:(n[1],n[2]) for a,n in z["notas"].items()} if z["b"] and len(next(iter(z["notas"].values())))>2 else "") for z in v])
