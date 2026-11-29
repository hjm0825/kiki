const escape=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function inline(text){return escape(text).replace(/\*\*([^*]+)\*\*/g,'<strong>$1</strong>').replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,(_,label,url)=>'<a href="'+url+'" target="_blank" rel="noopener noreferrer">'+label+'</a>');}
export function reportMarkup(text){
 const lines=String(text||'').split(/\r?\n/),out=[];let list=false;
 const endList=()=>{if(list){out.push('</ul>');list=false;}};
 for(let i=0;i<lines.length;i++){
  const line=lines[i];if(!line.trim()){endList();continue;}
  if(/^\s*\x60{3}/.test(line)){endList();const code=[];while(++i<lines.length&&!/^\s*\x60{3}/.test(lines[i]))code.push(lines[i]);out.push('<pre>'+escape(code.join('\n'))+'</pre>');continue;}
  if(line.includes('|')&&/^\s*\|?\s*:?-{3,}:?\s*\|/.test(lines[i+1]||'')){
   endList();const cells=s=>s.trim().replace(/^\||\|$/g,'').split('|').map(v=>v.trim());const headings=cells(line);out.push('<div class="table-wrap"><table><thead><tr>'+headings.map(h=>'<th>'+inline(h)+'</th>').join('')+'</tr></thead><tbody>');i++;
   while(i+1<lines.length&&lines[i+1].includes('|'))out.push('<tr>'+cells(lines[++i]).map(v=>'<td>'+inline(v)+'</td>').join('')+'</tr>');out.push('</tbody></table></div>');continue;
  }
  const heading=line.match(/^#{1,6}\s+(.+)$/);if(heading){endList();out.push('<h4>'+inline(heading[1])+'</h4>');continue;}
  const bullet=line.match(/^\s*(?:[-*]|\d+[.)])\s+(.+)$/);if(bullet){if(!list){out.push('<ul>');list=true;}out.push('<li>'+inline(bullet[1])+'</li>');continue;}
  endList();out.push('<p>'+inline(line)+'</p>');
 }endList();return out.join('');
}
