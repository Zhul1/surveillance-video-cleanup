"""Self-contained offline review cards. No server, storage or media uploads."""

import base64
import hashlib
import html
from urllib.parse import urlsplit

JS = """
const $=id=>document.getElementById(id);
const cards=[...document.querySelectorAll('article')];
const marks=new Map();
function filter(){
 let count=0;
 for(const c of cards){
   const show=(!$('group').value||c.dataset.group===$('group').value)
     && (!$('pending').checked||!marks.has(c.dataset.key))
     && c.dataset.search.includes($('search').value.trim().toLowerCase());
   c.hidden=!show;if(show)count++;
 }
 $('result').textContent='显示 '+count+' / '+cards.length+' · 已标注 '+marks.size+' · 待删除确认 '+[...marks.values()].filter(v=>v==='不需要保留（待删除确认）').length;
}
for (const g of new Set(cards.map(c=>c.dataset.group))) $('group').add(new Option(g,g));
for(const c of cards){
 const mark=c.querySelector('select');
 mark.value='';
 mark.onchange=()=>{
    const key=c.dataset.key;
    if(mark.value) marks.set(key,mark.value);else marks.delete(key);
    c.classList.toggle('marked',!!mark.value);c.classList.toggle('discard',mark.value==='不需要保留（待删除确认）');filter();
 };
}
for (const id of ['pending','search','group']) $(id).oninput=filter;
$('save').onclick=()=>{
 const a=document.createElement('a');
 a.href=URL.createObjectURL(new Blob([JSON.stringify([...marks].map(([id,decision])=>({id,decision})),null,2)],{type:'application/json'}));
 a.download='ChronoCam-review.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000);
};
filter();
"""
CSS = """
*{box-sizing:border-box}body{margin:auto;padding:3vw;max-width:1600px;background:#f5f5ef;color:#19332c;font:16px/1.6 system-ui}
h1{letter-spacing:-.04em;margin:8px 0}small{color:#41665b}a{color:#176651}nav{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:12px 0;position:sticky;top:0;background:#f5f5efee;backdrop-filter:blur(8px)}
select,input,button{border-radius:8px;padding:8px;font:inherit;background:white;border:1px solid #cedbd5;color:inherit;max-width:100%}button{background:#145844;color:white;cursor:pointer}
main{display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(min(100%,var(--width)),1fr))}
article{background:white;border-radius:12px;padding:14px;border:2px solid transparent;overflow-wrap:anywhere}
article.marked{border-color:#328263}article.discard{border-color:#b44b28;background:#fff3ec}img{display:block;width:100%;border-radius:5px;margin-bottom:10px}
article select{margin-top:10px;width:100%}span{display:inline-block;padding:6px 12px;background:#e2ede5;margin:4px;border-radius:8px}
@media(max-width:640px){nav{position:static}}
"""


def card(key, group, image, details, link=""):
    esc = html.escape
    for value in (image, link):
        if not value:
            continue
        url = urlsplit(value)
        if value == image and value.startswith("data:image/jpeg;base64,"):
            continue
        if (
            url.scheme not in ("", "file")
            or url.netloc
            or "\\" in value
            or value.startswith("//")
        ):
            raise ValueError("only local review resources are supported")
    src = esc(image)
    # A card may reference an image in the same private folder or a data URI.
    href = f'<a href="{esc(link)}">打开原片</a>' if link else ""
    return f'''<article data-key="{esc(str(key))}" data-group="{esc(group)}" data-search="{esc((str(key) + " " + details).lower())}">
    <img src="{src}" loading="lazy" alt="复核抽帧"><b>{esc(group)}</b> · {esc(details)} {href}
    <select aria-label="标注"><option value="">未标注</option><option>珍藏</option><option>保留上下文</option><option>需要再看</option><option>不需要保留（待删除确认）</option></select></article>'''


def panel(title, summary, cards, wide=False):
    digest = base64.b64encode(hashlib.sha256(JS.encode()).digest()).decode()
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data: {"file:" if wide else ""}; style-src 'unsafe-inline'; script-src 'sha256-{digest}'">
    <title>{html.escape(title)}</title><style>{CSS}main{{--width:{"590" if wide else "315"}px}}</style>
    <small>CHRONOCAM　/　离线复核</small><h1>{html.escape(title)}</h1>{summary}
    <p>短暂出镜可能漏检。标注仅留在当前页面，关闭前请导出。选“不需要保留”仅记录复核意见，改回“未标注”可撤销。标注不构成删除授权，原片保持不变。</p>
    <nav><select id="group" aria-label="分类"><option value="">全部分类</option></select>
    <input type="search" id="search" placeholder="搜索时间、编号或线索"><label><input type="checkbox" id="pending">只看未标注</label>
    <button id="save">导出标注</button><small id="result"></small></nav>
    <main>{"".join(cards)}</main><script>{JS}</script></html>"""
