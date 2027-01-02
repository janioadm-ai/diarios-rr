# leituras rápidas das dez páginas da edição de amostra (27/09/1999)
import sys,os,json,time; os.environ['TESSDATA_PRECISO']='/home/claude/leis/tess_best'; sys.path[:0]=['/home/claude/leis','/home/claude/diarios-rr/scripts']; import releitura as R, baixar_ed as B, pymupdf
from multiprocessing import Pool
D="1999-09-27"
def um(p):
    pg=pymupdf.open(B.pdf(D))[p-1]; o={"antiga":R.leitura_antiga(pg)}; t0=time.time()
    for k,v in R.TESSERACT.items(): o[k]=R.leitura_tesseract(pg,*v)
    for dpi in (150,200,300): o[f"pp{dpi}"]=R.leitura_pp(pg,dpi)
    return p,[round(pg.rect.width*10),round(pg.rect.height*10)],o,round(time.time()-t0)
if __name__=="__main__":
    with Pool(2) as pool, open('/home/claude/leis/amostra_leituras.jsonl','w') as h:
        for p,m,o,s in pool.imap(um,range(1,11)): h.write(json.dumps({"p":p,"m":m,"l":o},ensure_ascii=False)+"\n"); h.flush(); print(p,m,s,"s",{k:len(v) for k,v in o.items()},flush=True)
