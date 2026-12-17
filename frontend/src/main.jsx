import React, {useEffect, useId, useMemo, useRef, useState} from 'react';
import {createRoot} from 'react-dom/client';
import '@fontsource-variable/ibm-plex-sans';
import '@fontsource/ibm-plex-mono/400.css';
import '@fontsource/ibm-plex-mono/500.css';
import './tokens.css';
import './style.css';

const SAMPLE_VERSIONS=['2026.3','2026.2','2026.1'];
const VERSION_RE=/\b(20\d{2}\.\d{1,2}(?:\.\d{1,3})?)\b/;
const STARTERS=[
  v=>`What's new in Tableau ${v} compared with the previous version?`,
  v=>`What are the known issues in Tableau ${v}?`,
  v=>`Are there any security changes in Tableau ${v}?`,
];

/* ---------- helpers ---------- */

function safeUrl(value){
  try{
    const u=new URL(value);
    return ['https:','http:'].includes(u.protocol)?u.href:null;
  }catch{
    return null;
  }
}

function hostOf(value){
  try{return new URL(value).hostname.replace(/^www\./,'');}catch{return '';}
}

function pathLabel(value){
  try{
    const parts=new URL(value).pathname.split('/').filter(Boolean)
      .filter(p=>!/^(s|en|en-us|en_us|support|articles?|html|index\.html?)$/i.test(p))
      .map(p=>decodeURIComponent(p).replace(/\.html?$/,'').replace(/[-_]+/g,' '));
    return parts.slice(-3).join(' › ');
  }catch{return '';}
}

function sourceTitle(c){
  const t=(c.source_title||'').trim();
  const host=hostOf(c.source_url);
  if(t&&t!==c.source_url&&t.replace(/^www\./,'')!==host) return t;
  return pathLabel(c.source_url)||host||'Source';
}

const COMMUNITY_SITES=[['reddit.com','Reddit'],['stackoverflow.com','Stack Overflow'],['stackexchange.com','Stack Exchange'],
  ['community.tableau.com','Tableau Community'],['forums.tableau.com','Tableau Community'],['trailhead.salesforce.com','Trailblazer Community'],
  ['trailblazer.salesforce.com','Trailblazer Community'],['medium.com','Medium'],['youtube.com','YouTube'],['linkedin.com','LinkedIn'],['github.com','GitHub']];
const TRUSTED_SITES=['tableau.com','salesforce.com','force.com','salesforce-sites.com'];
function classifySource(c){
  if(c.kind) return {kind:c.kind,site:c.site||hostOf(c.source_url)};
  const host=hostOf(c.source_url);
  const within=d=>host===d||host.endsWith('.'+d);
  const hit=COMMUNITY_SITES.find(([d])=>within(d));
  if(hit) return {kind:'community',site:hit[1]};
  return TRUSTED_SITES.some(within)?{kind:'trusted',site:/salesforce|force\.com/.test(host)?'Salesforce':'Tableau'}:{kind:'community',site:host||'Web'};
}
// Questions where hearing from other users helps; the community check runs alongside the official answer for these.
const COMMUNITY_AUTO=/\b(issues?|bugs?|problems?|errors?|crash\w*|slow\w*|performance|upgrad\w*|fail\w*|broken|workarounds?|stable|stability|regressions?)\b/i;
const COMMUNITY_ASK=/\b(reddit|stack\s?overflow|forums?|community|chatter|sentiment|(users?|people|admins?|customers?)\s+(are\s+)?(saying|say|report\w*|complain\w*|discuss\w*))\b/i;
const commKey=(v,q)=>`${v}|${(q||'').trim().toLowerCase()}`;

function unwrapAnswerText(raw){
  const s=String(raw||'').trim();
  const start=s.indexOf('{');
  const end=s.lastIndexOf('}');
  if(start!==-1&&end>start&&s.includes('"answer"')){
    try{
      const parsed=JSON.parse(s.slice(start,end+1));
      if(parsed&&typeof parsed.answer==='string') return parsed.answer;
    }catch{}
  }
  return s;
}

const STATUS_RE=/(\*\*[^*]+\*\*|\[(?:GA(?:\/Introduced)?|Beta|Preview|Coming Soon|Unknown|Beta in [^/\]]+(?:\/[^\]]+)?|Unknown status|OFFICIALLY_CONFIRMED|OFFICIALLY_ACKNOWLEDGED|COMMUNITY_REPORTED|FIXED|OPEN|UNDER_INVESTIGATION|WORKAROUND_AVAILABLE)\])/gi;

function statusTone(label){
  const low=label.toLowerCase();
  if(low.startsWith('ga')||low==='fixed'||low.includes('confirmed')) return 'ok';
  if(low.includes('beta')||low.includes('preview')||low.includes('workaround')||low.includes('acknowledged')) return 'warn';
  if(low.includes('coming soon')) return 'info';
  if(low==='open'||low.includes('investigation')) return 'danger';
  return 'muted';
}

function RichInline({text}){
  return String(text||'').split(STATUS_RE).map((seg,i)=>{
    if(/^\*\*.*\*\*$/.test(seg)) return <strong key={i}>{seg.slice(2,-2)}</strong>;
    if(/^\[.*\]$/.test(seg)){
      const label=seg.slice(1,-1).replace(/_/g,' ');
      return <span key={i} className={'tag tag-'+statusTone(label)}>{label}</span>;
    }
    return <React.Fragment key={i}>{seg}</React.Fragment>;
  });
}

function FormattedAnswer({text}){
  const lines=unwrapAnswerText(text).split('\n');
  const blocks=[];
  let bullets=[];
  const flush=()=>{
    if(bullets.length){
      blocks.push(<ul className="ans-list" key={'ul'+blocks.length}>{bullets.map((b,i)=><li key={i}><RichInline text={b}/></li>)}</ul>);
      bullets=[];
    }
  };
  lines.forEach((raw,idx)=>{
    const line=raw.trim();
    if(!line){flush();return;}
    if(/^([-•*]|\d+[.)])\s+/.test(line)){bullets.push(line.replace(/^([-•*]|\d+[.)])\s+/,''));return;}
    flush();
    if(/^[A-Za-z0-9\s\-/&]+:$/.test(line)||/^#{1,4}\s+/.test(line)){
      blocks.push(<h4 className="ans-heading" key={'h'+idx}>{line.replace(/^#{1,4}\s+/,'').replace(/:$/,'')}</h4>);
    }else{
      blocks.push(<p className="ans-para" key={'p'+idx}><RichInline text={line}/></p>);
    }
  });
  flush();
  return <div className="answer-body">{blocks}</div>;
}

function openWebText(r){
  const col=r.collection||{};
  const lines=['','','OPEN-WEB REPORT (user reports from public sites, not confirmed by Tableau)',r.overall||r.headline||''];
  if(r.key_points?.length) lines.push('','Key takeaways:',...r.key_points.map((k,i)=>`${i+1}. ${k.text}${k.refs?.length?` [findings ${k.refs.join(', ')}]`:''}`));
  if(r.themes?.length) lines.push('','Themes:',...r.themes.map(t=>`- ${t.title} (findings ${t.refs.join(', ')})${t.summary?`: ${t.summary}`:''}`));
  if(r.findings?.length) lines.push('','Findings:',...r.findings.map((f,i)=>`[${i+1}] ${f.theme||f.category} · ${f.product} · ${f.status} — ${f.topic}: ${f.detail}`
    +(f.workaround?` Workaround: ${f.workaround}`:'')+(RELEVANCE_LABEL[f.relevance]?` (${RELEVANCE_LABEL[f.relevance]})`:'')
    +`\n     ${f.confirmed?'Record':'Thread'}: "${f.thread}" — ${f.source_name||f.site}${f.date?`, ${f.date}`:''} — ${f.url}`));
  if(col.searches?.length) lines.push('',`Collected from (${col.findings||0} findings, ${col.threads||0} threads, ${col.sites?.length||0} sites, ${col.collected_at||''}):`,
    ...col.searches.map(q=>`- ${q.priority?q.priority+' ':''}${q.name} (${q.method||'Web search'}): ${q.status==='ok'?q.found+' findings':STATUS_LABEL[q.status]||q.status}${q.note?' — '+q.note:''}`));
  return lines.join('\n');
}

function plainAnswer(qa,rel,comm){
  const all=[...(qa.citations||[]),...(comm?.citations||[])].filter((c,i,a)=>a.findIndex(x=>x.source_url===c.source_url)===i);
  const list=kind=>all.filter(c=>classifySource(c).kind===kind).map((c,i)=>`[${i+1}] ${sourceTitle(c)} — ${c.source_url}`).join('\n');
  const subs=rel?.releases?.length?`\n\nMaintenance releases of ${rel.family}:\n`+rel.releases.map(r=>`- ${r.title}${r.tag?` (${r.tag})`:''}: ${r.detail}`).join('\n'):'';
  const report=qa.community_only?qa.community:comm;
  const talk=report?.findings?openWebText(report):!qa.community_only&&comm?.sections?.length?`\n\nWhat users are saying (open sources):\n`+comm.sections.map(sec=>
    `${sec.title}:\n`+sec.items.map(it=>`- ${it.title}${it.tag?` [${it.tag}]`:''}: ${it.detail}${it.url?` (${it.url})`:''}`).join('\n')).join('\n'):'';
  const trusted=list('trusted'),open=list('community');
  return `${qa.community_only&&report?.findings?'':unwrapAnswerText(qa.answer)}${subs}${talk}${trusted?`\n\nTrusted sources:\n${trusted}`:''}${open?`\n\nOpen sources:\n${open}`:''}`;
}

const familyOf=v=>String(v||'').split('.').slice(0,2).join('.');
const STORE_KEY='vizintel-chat-v1';
function loadChat(){
  try{
    const saved=JSON.parse(localStorage.getItem(STORE_KEY)||'null');
    if(!saved||!Array.isArray(saved.qaList)) return null;
    const releases={};
    for(const [k,r] of Object.entries(saved.releases||{})) releases[k]=r?.status==='loading'?{status:'stale'}:r;
    const community={};
    for(const [k,r] of Object.entries(saved.community||{})) community[k]=r?.status==='loading'?{status:'stale'}:r;
    return {version:String(saved.version||''),qaList:saved.qaList,releases,community};
  }catch{return null;}
}

/* ---------- maintenance releases (sub-versions) ---------- */

function ReleaseTimeline({family,rel,asked,onPick,onRetry,disabled}){
  const [showAll,setShowAll]=useState(false);
  if(!rel||rel.status==='loading'||rel.status==='stale'){
    return (
      <section className="brief-section release-section is-loading" aria-busy="true">
        <header className="brief-section-head">
          <span className="brief-icon" aria-hidden="true"><Icon name="layers"/></span>
          <h4>Maintenance releases</h4>
          <span className="brief-note">Checking {family}.x updates…</span>
        </header>
        <div className="release-skeleton" aria-hidden="true"><span/><span/><span/></div>
      </section>
    );
  }
  if(rel.status==='error'){
    return (
      <section className="brief-section release-section">
        <header className="brief-section-head">
          <span className="brief-icon" aria-hidden="true"><Icon name="layers"/></span>
          <h4>Maintenance releases</h4>
          <span className="brief-note">Couldn't check {family}.x updates.</span>
          <button type="button" className="ghost-btn release-retry" onClick={onRetry}><Icon name="retry"/><span>Try again</span></button>
        </header>
      </section>
    );
  }
  const GENERIC=/^bug fixes and stability updates\.?$/i;
  const list=(rel.releases||[]).map(r=>({...r,detail:GENERIC.test(r.detail||'')?'':r.detail}));
  const allGeneric=list.every(r=>!r.detail);
  if(!list.length){
    return (
      <p className="release-empty"><Icon name="layers"/>
        <span>Couldn't confirm the {family}.x maintenance releases from official pages. Older release pages are often retired. <button type="button" className="release-more" onClick={onRetry}>Check again</button></span>
      </p>
    );
  }
  return (
    <section className="brief-section release-section" aria-label={`Maintenance releases of Tableau ${family}`}>
      <header className="brief-section-head">
        <span className="brief-icon" aria-hidden="true"><Icon name="layers"/></span>
        <h4>Maintenance releases</h4>
        <span className="brief-note">{list.length} {list.length===1?'update':'updates'} to {family} · newest first{allGeneric?' · bug-fix and stability updates':''}</span>
        <span className="brief-count readout">{list.length}</span>
      </header>
      <ol className="release-timeline">
        {(showAll?list:list.slice(0,6)).map((r,i)=>(
          <li key={r.title} className={(i===0?'is-latest ':'')+(r.title===asked?'is-asked':'')}>
            <span className="release-dot" aria-hidden="true"/>
            <div className="release-row">
              <span className="release-version">{r.title}</span>
              {i===0&&<span className="tag tag-ok">Latest</span>}
              {r.title===asked&&<span className="tag tag-info">Your version</span>}
              {r.tag&&<span className="release-date readout">{r.tag}</span>}
              <button type="button" className="release-more" disabled={disabled} onClick={()=>onPick(r.title)} aria-label={`What changed in Tableau ${r.title}?`}>
                What changed?<Icon name="arrow"/>
              </button>
            </div>
            {r.detail&&<p className="item-detail">{r.detail}</p>}
          </li>
        ))}
      </ol>
      {list.length>6&&(
        <button type="button" className="ghost-btn release-toggle" aria-expanded={showAll} onClick={()=>setShowAll(v=>!v)}>
          <span>{showAll?'Show fewer':`Show all ${list.length} releases`}</span>
        </button>
      )}
    </section>
  );
}



/* ---------- structured brief (end-user view) ---------- */

// Sections are chosen and named by the agent for each question; `kind` only picks the icon, colour and layout.
const KIND_STYLE={
  new:{icon:'spark',tone:'accent',layout:'cards'},
  change:{icon:'retry',tone:'accent',layout:'cards'},
  performance:{icon:'gauge',tone:'accent',layout:'cards'},
  issue:{icon:'alert',tone:'warn',layout:'rows'},
  fix:{icon:'check',tone:'ok',layout:'rows'},
  security:{icon:'shield',tone:'info',layout:'rows'},
  compatibility:{icon:'plug',tone:'muted',layout:'rows'},
  action:{icon:'compass',tone:'accent',layout:'steps'},
  info:{icon:'info',tone:'muted',layout:'rows'},
  community:{icon:'chat',tone:'info',layout:'rows'},
};

const TAG_TONES=[
  [/^(ga|generally available|fixed|resolved|available|released|supported|low|no action)/i,'ok'],
  [/(beta|preview|workaround|medium|investigat|acknowledged|deprecat|changed|limited|partial)/i,'warn'],
  [/(open|high|critical|removed|breaking|unsupported|not supported|action required)/i,'danger'],
  [/(coming soon|planned|new|info|update|positive|question)/i,'info'],
  [/^(reported|common)$/i,'warn'],
];

function Tag({value}){
  if(!value) return null;
  const tone=(TAG_TONES.find(([re])=>re.test(value))||[null,'muted'])[1];
  return <span className={'tag tag-'+tone}>{value}</span>;
}

function ItemNote({text}){
  if(!text) return null;
  const m=text.match(/^([A-Za-z][A-Za-z ]{1,24}):\s*(.+)$/);
  return <p className="item-note"><Icon name="tool"/><span>{m?<><b>{m[1]}:</b> {m[2]}</>:text}</span></p>;
}

function BriefItem({it,step}){
  return (
    <li className={step?'step-item':undefined}>
      {step&&<span className="step-num" aria-hidden="true">{step}</span>}
      <div className="item-body">
        <div className="item-top"><strong>{it.title}</strong><Tag value={it.tag}/></div>
        {it.detail&&<p className="item-detail">{it.detail}</p>}
        <ItemNote text={it.note}/>
        {it.ref&&<span className="readout item-ref">{it.ref}</span>}
        {safeUrl(it.url)&&<a className="item-source" href={safeUrl(it.url)} target="_blank" rel="noreferrer">
          {it.site||hostOf(it.url)}<Icon name="out"/><span className="visually-hidden"> (opens in a new tab)</span></a>}
      </div>
    </li>
  );
}

function BriefSection({sec}){
  const style=KIND_STYLE[sec.kind]||KIND_STYLE.info;
  return (
    <section className={`brief-section tone-${style.tone}`}>
      <header className="brief-section-head">
        <span className="brief-icon" aria-hidden="true"><Icon name={style.icon}/></span>
        <h4>{sec.title}</h4>
        {sec.note&&<span className="brief-note">{sec.note}</span>}
        <span className="brief-count readout">{sec.items.length}</span>
      </header>
      <ul className={'layout-'+style.layout}>
        {sec.items.map((it,i)=><BriefItem key={i} it={it} step={style.layout==='steps'?i+1:null}/>)}
      </ul>
    </section>
  );
}

function BriefView({brief,patch}){
  const sections=brief.sections||[];
  // Once the maintenance-release list arrives, the recommendation also names the version to be on.
  const advice=[brief.recommendation].filter(Boolean);
  if(patch?.latest&&!(brief.recommendation||'').includes(patch.latest.title)){  // skip when the agent already named it
    const {latest,family,asked}=patch;
    const when=latest.tag?` (${latest.tag})`:'';
    advice.push(asked&&asked!==latest.title
      ?`You asked about ${asked}; the newest patch is ${latest.title}${when}. Moving up within ${family} is low-risk, but test your key dashboards, sign-in and data refreshes first.`
      :asked===latest.title
        ?`${latest.title} is the newest ${family} patch${when}, so you are on the latest fixes for this release.`
        :`If you run ${family}, update to ${latest.title}${when}, the latest maintenance release. Test your key dashboards, sign-in and data refreshes before rolling it out.`);
  }
  return (
    <div className="brief">
      {brief.headline&&<p className="brief-headline">{brief.headline}</p>}
      {brief.summary?.length>0&&(
        <ul className="brief-summary">
          {brief.summary.map((s,i)=><li key={i}><Icon name="check"/><span>{s}</span></li>)}
        </ul>
      )}
      {sections.length>=2&&(
        <dl className="glance" aria-label="At a glance" style={{'--cols':Math.min(sections.length,4)}}>
          {sections.slice(0,4).map((sec,i)=>{
            const flagged=sec.items.filter(it=>(TAG_TONES.find(([re])=>re.test(it.tag||''))||[])[1]==='danger').length;
            return (
              <div key={i}>
                <dt>{sec.title}</dt>
                <dd>{sec.items.length}{flagged>0&&<small> · {flagged} need attention</small>}</dd>
              </div>
            );
          })}
        </dl>
      )}
      {sections.map((sec,i)=><BriefSection key={i} sec={sec}/>)}
      {advice.length>0&&(
        <aside className="recommendation">
          <Icon name="compass"/>
          <div>
            <span className="section-label">Recommendation</span>
            {advice.length===1?<p>{advice[0]}</p>:<ul className="advice-list">{advice.map((a,i)=><li key={i}>{a}</li>)}</ul>}
          </div>
        </aside>
      )}
    </div>
  );
}

/* ---------- community pulse (open web, unverified) ---------- */

/* ---------- open-web report: what users say, tied to each thread ---------- */

const FINDING_GROUPS=[
  ['Bug or issue','Bugs and issues users report','alert','warn'],
  ['Upgrade','Upgrade experience','compass','accent'],
  ['Performance','Performance','gauge','accent'],
  ['Security','Security concerns','shield','info'],
  ['New feature','New features: what users think','spark','accent'],
  ['Praise','What users like','check','ok'],
  ['Question','Open questions','info','muted'],
];

// Themes are named by the agent from what users actually discuss; `kind` only picks the icon and colour.
const THEME_STYLE={issue:['alert','warn'],upgrade:['compass','accent'],performance:['gauge','accent'],security:['shield','info'],
  feature:['spark','accent'],praise:['check','ok'],question:['info','muted']};

function whenText(iso){
  try{
    const d=new Date(iso);
    return d.toLocaleString(undefined,{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'});
  }catch{return '';}
}

const RELEVANCE_LABEL={exact:null,family:'Same release family',year:'Same release year',related:'Related: other version'};
const STATUS_LABEL={ok:null,official:'In official briefing','not configured':'Not configured','not connected':'Not connected',
  failed:'Failed','timed out':'Timed out','not run':'Not run'};
const STATUS_TONE={official:'tag-ok','not configured':'tag-muted','not connected':'tag-muted',failed:'tag-danger','timed out':'tag-warn','not run':'tag-muted'};

function Finding({f,n}){
  const href=safeUrl(f.url);
  return (
    <li className="finding">
      <span className="finding-num readout" aria-label={`Finding ${n}`}>{n}</span>
      <div className="item-body">
        <div className="item-top"><strong>{f.topic}</strong><Tag value={f.status}/><span className="product-chip">{f.product}</span>
          {RELEVANCE_LABEL[f.relevance]&&<span className="product-chip relevance-chip">{RELEVANCE_LABEL[f.relevance]}</span>}</div>
        {f.detail&&<p className="item-detail">{f.detail}</p>}
        {f.workaround&&<ItemNote text={`Workaround: ${f.workaround}`}/>}
        <p className="finding-thread">
          <Icon name="chat"/>
          {href
            ?<a href={href} target="_blank" rel="noreferrer"><span className="finding-thread-title">{f.thread}</span><Icon name="out"/><span className="visually-hidden"> (opens in a new tab)</span></a>
            :<span className="finding-thread-title">{f.thread}</span>}
          <span className="finding-meta readout">{[f.priority&&f.source_name?`${f.priority} ${f.source_name}`:f.site,f.date,f.engagement].filter(Boolean).join(' · ')}</span>
        </p>
      </div>
    </li>
  );
}

function OpenWebReport({state,onRetry,inline}){
  const findings=state.findings||[];
  const col=state.collection||{};
  const searches=col.searches||[];
  const numbered=findings.map((f,i)=>({...f,n:i+1}));
  const groups=Array.isArray(state.themes)&&state.themes.length
    ?state.themes.map((t,i)=>{const [icon,tone]=THEME_STYLE[t.kind]||THEME_STYLE.question;
      return {cat:`${i}-${t.title}`,title:t.title,summary:t.summary,icon:t.confirmed?'shield':icon,tone:t.confirmed?'ok':tone,confirmed:t.confirmed,
        items:t.refs.map(r=>numbered[r-1]).filter(Boolean)};}).filter(g=>g.items.length)
    :FINDING_GROUPS.map(([cat,title,icon,tone])=>({cat,title,icon,tone,items:numbered.filter(f=>f.category===cat)})).filter(g=>g.items.length);
  return (
    <section className={'community-panel openweb'+(inline?' is-inline':'')} aria-label="Open-web report: what Tableau users are saying">
      <header className="brief-section-head">
        <span className="brief-icon" aria-hidden="true"><Icon name="chat"/></span>
        <h4>Open-web report</h4>
        <span className="community-badge">Open sources</span>
        <span className="brief-note">{state.cached?'from recent research':col.seconds?`collected in ${Math.round(col.seconds)}s`:''}</span>
        {state.partial&&<button type="button" className="ghost-btn release-retry" onClick={onRetry}><Icon name="retry"/><span>Retry missing</span></button>}
      </header>
      <p className="community-lead">{state.overall||state.headline}</p>
      <dl className="glance openweb-stats" style={{'--cols':4}}>
        <div><dt>Findings</dt><dd>{col.findings??findings.length}</dd></div>
        <div><dt>Threads and articles</dt><dd>{col.threads??0}</dd></div>
        <div><dt>Sites</dt><dd>{col.sites?.length??0}</dd></div>
        <div><dt>Sources with findings</dt><dd>{col.sources_used??searches.filter(q=>q.found).length}<small className="stat-of"> / {searches.length}</small></dd></div>
      </dl>
      {state.notes?.map((n,i)=><p key={i} className="community-disclaimer"><Icon name="alert"/><span>{n}</span></p>)}

      {state.key_points?.length>0&&(
        <div className="openweb-block">
          <h5 className="section-label">Key takeaways</h5>
          <ol className="takeaways">
            {state.key_points.map((k,i)=>(
              <li key={i}><span>{k.text}</span>
                {k.refs?.length>0&&<span className="ref-chips" aria-label={`Based on findings ${k.refs.join(', ')}`}>{k.refs.map(r=><span key={r} className="ref-chip readout">{r}</span>)}</span>}
              </li>
            ))}
          </ol>
        </div>
      )}

      {groups.map(g=>(
        <div key={g.cat} className={`openweb-block tone-${g.tone}${g.confirmed?' is-confirmed':''}`}>
          <h5 className="openweb-group"><span className="brief-icon" aria-hidden="true"><Icon name={g.icon}/></span>{g.title}
            {g.confirmed&&<span className="community-badge official-badge">Official · confirmed</span>}<span className="readout">{g.items.length}</span></h5>
          {g.summary&&<p className="theme-summary">{g.summary}</p>}
          <ul className="findings">{g.items.map(f=><Finding key={f.n} f={f} n={f.n}/>)}</ul>
        </div>
      ))}

      <details className="openweb-block collection" open={!findings.length}>
        <summary><span className="section-label">Where this was collected from</span><span className="sources-hint">{searches.length} sources · {col.sites?.length||0} sites · {whenText(col.collected_at||state.checked_at)}</span></summary>
        <table className="collection-table">
          <thead><tr><th scope="col">Priority</th><th scope="col">Source</th><th scope="col">How</th><th scope="col">Findings</th></tr></thead>
          <tbody>
            {searches.map((q,i)=>(
              <tr key={i} className={q.found?'has-findings':undefined}>
                <td><span className={'prio prio-'+(q.priority||'').toLowerCase()}>{q.priority||'—'}</span></td>
                <td><strong>{q.name}</strong>{q.data&&<small className="collection-data">{q.data}</small>}
                  {q.query&&q.method==='Web search'&&<small className="readout collection-query">{q.query}</small>}
                  {q.note&&<small className="collection-note">{q.note}</small>}</td>
                <td className="readout">{q.method||'Web search'}</td>
                <td>{STATUS_LABEL[q.status]?<span className={'tag '+(STATUS_TONE[q.status]||'tag-muted')}>{STATUS_LABEL[q.status]}</span>:q.found}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {col.sites?.length>0&&<p className="collection-sites">{col.sites.map(x=><span key={x.site} className="site-chip site-community">{x.site} · {x.threads}</span>)}</p>}
        <p className="community-disclaimer"><Icon name="info"/><span>Collected by VizIntel on {whenText(col.collected_at||state.checked_at)} from {(state.checked||[]).join(', ')||'public sources'}. Apart from the Salesforce Known Issues records, these are user reports, not confirmed by Tableau; check the official notes before acting on them.</span></p>
      </details>
    </section>
  );
}

function CommunityPanel({state,onLoad,onRetry,disabled,inline}){
  if(state?.status==='done'&&Array.isArray(state.findings)) return <OpenWebReport state={state} onRetry={onRetry} inline={inline}/>;
  const head=(note,action)=>(
    <header className="brief-section-head">
      <span className="brief-icon" aria-hidden="true"><Icon name="chat"/></span>
      <h4>Open-web report</h4>
      <span className="community-badge">Open sources</span>
      {note&&<span className="brief-note">{note}</span>}
      {action}
    </header>
  );
  if(!state){
    return (
      <section className="community-panel is-idle">
        {head(null,<button type="button" className="ghost-btn community-load" disabled={disabled} onClick={onLoad}><Icon name="chat"/><span>Build open-web report</span></button>)}
      </section>
    );
  }
  if(state.status==='loading'||state.status==='stale'){
    return (
      <section className="community-panel is-loading" aria-busy="true">
        {head('Collecting what users say in forums, blogs and Reddit…')}
        <div className="release-skeleton" aria-hidden="true"><span/><span/><span/></div>
      </section>
    );
  }
  if(state.status==='error'){
    return (
      <section className="community-panel">
        {head("Couldn't check community sources.",<button type="button" className="ghost-btn release-retry" onClick={onRetry}><Icon name="retry"/><span>Try again</span></button>)}
      </section>
    );
  }
  const sections=state.sections||[];
  return (
    <section className={'community-panel'+(inline?' is-inline':'')} aria-label="What Tableau users are saying on community sites">
      {!inline&&head(state.cached?'from recent research':null,state.partial&&<button type="button" className="ghost-btn release-retry" onClick={onRetry}><Icon name="retry"/><span>Retry missing</span></button>)}
      {inline&&<p className="community-disclaimer"><Icon name="info"/><span>These are user reports from community sites, not confirmed by Tableau. Check official notes before acting on them.</span></p>}
      {!inline&&<p className="community-lead">{state.headline}</p>}
      {state.checked?.length>0&&<p className="community-checked readout">Checked: {state.checked.join(' · ')}</p>}
      {state.notes?.map((n,i)=><p key={i} className="community-disclaimer"><Icon name="alert"/><span>{n}</span></p>)}
      {state.summary?.length>0&&<ul className="community-summary">{state.summary.map((s,i)=><li key={i}>{s}</li>)}</ul>}
      {sections.length>0&&(
        <div className="community-grid" style={{'--cols':Math.min(sections.length,2)}}>
          {sections.map((sec,i)=>(
            <div key={i} className="community-col">
              <h5>{sec.title}<span className="readout">{sec.items.length}</span></h5>
              <ul className="layout-rows">{sec.items.map((it,j)=><BriefItem key={j} it={it}/>)}</ul>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

function SourceGroups({cites}){
  const groups=[['trusted','Trusted sources','Official Tableau and Salesforce pages'],['community','Open sources','Forums, GitHub, Stack Overflow, blogs and videos']]
    .map(([kind,label,hint])=>({kind,label,hint,items:cites.filter(c=>classifySource(c).kind===kind)})).filter(g=>g.items.length);
  return groups.map(g=>(
    <div key={g.kind} className={'source-group source-group-'+g.kind}>
      <h5><Icon name={g.kind==='trusted'?'shield':'chat'}/>{g.label}<span className="readout">{g.items.length}</span><small>{g.hint}</small></h5>
      <ol className="source-list">
        {g.items.map((c,ci)=>{
          const href=safeUrl(c.source_url);
          const title=sourceTitle(c);
          const {site}=classifySource(c);
          return (
            <li key={ci} style={{'--i':ci}}>
              <span className="source-num" aria-hidden="true">{String(ci+1).padStart(2,'0')}</span>
              {href
                ?<a className="source-link" href={href} target="_blank" rel="noreferrer">
                  <span className="source-title">{title}</span>
                  <span className="source-host"><span className={'site-chip site-'+g.kind}>{site}</span>{hostOf(href)}<Icon name="out"/></span>
                  <span className="visually-hidden"> (opens in a new tab)</span>
                </a>
                :<span className="source-title">{title}</span>}
              {c.quote&&<q className="source-quote">{c.quote}</q>}
            </li>
          );
        })}
      </ol>
    </div>
  ));
}

/* ---------- the signature: release radar ---------- */

const GOLDEN=137.508;
function blipPosition(i){
  const angle=(i*GOLDEN-90)*Math.PI/180;
  const r=34+((i*29)%46);
  return {x:100+r*Math.cos(angle),y:100+r*Math.sin(angle)};
}

function Radar({mode='idle',blips=0,rings,size,className=''}){
  const ringLabels=rings||[];
  const gid='sweep'+useId().replace(/:/g,'');
  return (
    <svg
      className={`radar radar-${mode} ${className}`}
      viewBox="0 0 200 200"
      width={size}
      height={size}
      aria-hidden="true"
      focusable="false"
    >
      <defs>
        <linearGradient id={gid} x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="var(--accent)" stopOpacity="0"/>
          <stop offset="1" stopColor="var(--accent)" stopOpacity=".38"/>
        </linearGradient>
      </defs>
      <g className="radar-grid">
        {[30,55,80].map(r=><circle key={r} cx="100" cy="100" r={r} pathLength="1"/>)}
        <line x1="100" y1="12" x2="100" y2="188"/>
        <line x1="12" y1="100" x2="188" y2="100"/>
        {Array.from({length:24}).map((_,i)=>{
          const a=i*15*Math.PI/180;const long=i%6===0;
          return <line key={i} className="tick" x1={100+(long?84:88)*Math.cos(a)} y1={100+(long?84:88)*Math.sin(a)} x2={100+92*Math.cos(a)} y2={100+92*Math.sin(a)}/>;
        })}
      </g>
      {ringLabels.map((label,i)=>(
        <text key={label} className="ring-label" x={100+4} y={100-[30,55,80][i]-3}>{label}</text>
      ))}
      <g className="radar-sweep">
        <path d="M100 100 L100 18 A82 82 0 0 1 158 42 Z" fill={`url(#${gid})`} transform="rotate(-45 100 100)"/>
        <line x1="100" y1="100" x2="100" y2="18" className="sweep-arm"/>
      </g>
      <g className="radar-blips">
        {Array.from({length:Math.min(blips,14)}).map((_,i)=>{
          const p=blipPosition(i);
          return (
            <g key={i} className="blip" style={{'--i':i,transformOrigin:`${p.x}px ${p.y}px`}}>
              <circle cx={p.x} cy={p.y} r="7" className="blip-halo"/>
              <circle cx={p.x} cy={p.y} r="2.6" className="blip-core"/>
            </g>
          );
        })}
      </g>
      <circle cx="100" cy="100" r="2.4" className="radar-core"/>
    </svg>
  );
}

/* ---------- small pieces ---------- */

function Icon({name}){
  const paths={
    plus:<path d="M12 5v14M5 12h14"/>,
    arrow:<path d="M5 12h13M13 6l6 6-6 6"/>,
    up:<path d="M12 19V5M6 11l6-6 6 6"/>,
    chevUp:<path d="M6 15l6-6 6 6"/>,
    file:<><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h4"/></>,
    logout:<path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3M10 8l-4 4 4 4M6 12h10"/>,
    chevDown:<path d="M6 9l6 6 6-6"/>,
    toEnd:<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>,
    stop:<rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor" stroke="none"/>,
    copy:<><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a1 1 0 0 1 1-1h10"/></>,
    check:<path d="M5 12.5l4.5 4.5L19 7.5"/>,
    out:<path d="M14 5h5v5M19 5l-8 8M18 14v4a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h4"/>,
    download:<path d="M12 4v11M7 10l5 5 5-5M5 19h14"/>,
    sun:<><circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/></>,
    moon:<path d="M19.5 14.5A7.5 7.5 0 0 1 9.5 4.5a7.5 7.5 0 1 0 10 10z"/>,
    retry:<path d="M4 12a8 8 0 0 1 14-5.3M20 4v5h-5M20 12a8 8 0 0 1-14 5.3M4 20v-5h5"/>,
    x:<path d="M6 6l12 12M18 6L6 18"/>,
    menu:<path d="M4 7h16M4 12h16M4 17h16"/>,
    spark:<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6.3 6.3l2.5 2.5M15.2 15.2l2.5 2.5M6.3 17.7l2.5-2.5M15.2 8.8l2.5-2.5"/>,
    alert:<><path d="M12 4 2.8 19.5h18.4z"/><path d="M12 10v4M12 17h.01"/></>,
    shield:<><path d="M12 3l7 3v5.5c0 4.4-3 7.9-7 9.5-4-1.6-7-5.1-7-9.5V6z"/><path d="M9 12l2 2 4-4"/></>,
    compass:<><circle cx="12" cy="12" r="9"/><path d="M15.5 8.5l-2 5-5 2 2-5z"/></>,
    layers:<><path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/></>,
    gauge:<><path d="M4.5 17a8.5 8.5 0 1 1 15 0"/><path d="M12 13l4-4"/></>,
    plug:<path d="M9 3v5M15 3v5M7 8h10v3a5 5 0 0 1-10 0zM12 16v5"/>,
    info:<><circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5h.01"/></>,
    chat:<><path d="M4 5h16v10H9l-5 4z"/><path d="M8 9h8M8 12h5"/></>,
    tool:<path d="M14.5 6.5a4 4 0 0 0-5.3 5.3L4 17l3 3 5.2-5.2a4 4 0 0 0 5.3-5.3l-2.6 2.6-2.4-.6-.6-2.4z"/>,
  };
  return <svg className="icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">{paths[name]}</svg>;
}

function CopyButton({getText,label='Copy answer'}){
  const [done,setDone]=useState(false);
  return (
    <button
      type="button"
      className="ghost-btn copy-btn"
      aria-label={done?'Copied':label}
      onClick={()=>navigator.clipboard?.writeText(getText()).then(()=>{setDone(true);setTimeout(()=>setDone(false),1600);})}
    >
      <Icon name={done?'check':'copy'}/><span aria-hidden="true">{done?'Copied':label}</span>
    </button>
  );
}

/* ---------- quick jump between questions ---------- */
function JumpRail({qaList}){
  const [active,setActive]=useState(qaList.length-1);
  useEffect(()=>{
    let frame=0;
    const update=()=>{
      frame=0;
      const turns=[...document.querySelectorAll('article.turn[id^="turn-"]')];
      const line=innerHeight*0.35; let current=0;
      turns.forEach((t,i)=>{ if(t.getBoundingClientRect().top<=line) current=i; });
      if(innerHeight+scrollY>=document.documentElement.scrollHeight-4) current=turns.length-1;   // at the end: the last question
      setActive(current);
    };
    const onScroll=()=>{ if(!frame) frame=requestAnimationFrame(update); };
    update();
    addEventListener('scroll',onScroll,{passive:true}); addEventListener('resize',onScroll);
    return ()=>{ removeEventListener('scroll',onScroll); removeEventListener('resize',onScroll); cancelAnimationFrame(frame); };
  },[qaList.length]);
  const smooth=()=>matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth';
  const go=i=>{
    const n=Math.max(0,Math.min(qaList.length-1,i));
    document.getElementById(`turn-${n}`)?.scrollIntoView({behavior:smooth(),block:'start'});
    setActive(n);
  };
  const toLatest=()=>document.querySelector('.feed-end')?.scrollIntoView({behavior:smooth(),block:'end'});
  useEffect(()=>{
    const onKey=e=>{
      if(!e.altKey||e.ctrlKey||e.metaKey) return;
      if(e.key==='ArrowUp'){ e.preventDefault(); go(active-1); }
      if(e.key==='ArrowDown'){ e.preventDefault(); go(active+1); }
    };
    addEventListener('keydown',onKey); return ()=>removeEventListener('keydown',onKey);
  });
  if(qaList.length<2) return null;
  return (
    <nav className="jump-rail" aria-label="Jump between questions">
      <button type="button" className="jump-btn" onClick={()=>go(active-1)} disabled={active<=0}
              aria-label="Previous question" title="Previous question (Alt+↑)"><Icon name="chevUp"/></button>
      <ol className="jump-list">
        {qaList.map((qa,i)=>(
          <li key={i}>
            <button type="button" className={'jump-chip'+(i===active?' is-active':'')} onClick={()=>go(i)}
                    aria-current={i===active?'true':undefined}
                    title={`${qa.question||`Briefing on Tableau ${qa.version}`} · Tableau ${qa.version}`}>
              Q{String(i+1).padStart(2,'0')}
            </button>
          </li>
        ))}
      </ol>
      <button type="button" className="jump-btn" onClick={()=>go(active+1)} disabled={active>=qaList.length-1}
              aria-label="Next question" title="Next question (Alt+↓)"><Icon name="chevDown"/></button>
      <span className="jump-sep" aria-hidden="true"/>
      <button type="button" className="jump-btn" onClick={toLatest} aria-label="Jump to latest answer" title="Jump to latest answer"><Icon name="toEnd"/></button>
    </nav>
  );
}

function AnswerTurn({qa,index,onFollowUp,disabled,rel,onRetryReleases,comm,onLoadCommunity}){
  const showComm=!qa.community_only&&!qa.out_of_scope&&!qa.release_list;
  const commDone=showComm&&comm?.status==='done'?comm:null;
  const cites=[...(qa.citations||[]),...(commDone?.citations||[])].filter((c,i,a)=>a.findIndex(x=>x.source_url===c.source_url)===i);
  const trustedCount=cites.filter(c=>classifySource(c).kind==='trusted').length;
  const family=familyOf(qa.version);
  const relList=(qa.overview||qa.release_list)&&rel?.status==='done'?rel.releases||[]:[];
  const latest=relList[0];
  const patch=qa.overview&&latest?{latest,family,asked:qa.version!==family?qa.version:null}:null;
  const followups=[...(qa.followups||[]),
    ...(latest?[`What changed in Tableau ${latest.title}?`,`Summarise the fixes in the earlier ${family} maintenance releases`,
      `Is ${latest.title} different for Tableau Desktop and Tableau Server?`]:[])]
    .filter((f,i,a)=>a.findIndex(x=>x.toLowerCase()===f.toLowerCase())===i).slice(0,5);
  return (
    <article className="turn" id={`turn-${index}`} aria-labelledby={`q-${index}`}>
      <div className="query">
        <span className="query-mark" aria-hidden="true">Q{String(index+1).padStart(2,'0')}</span>
        <h3 id={`q-${index}`} className="query-text">{qa.question}</h3>
      </div>
      <div className="answer-panel">
        <header className="answer-head">
          <Radar mode="done" blips={cites.length} className="radar-mini" size={44}/>
          <div className="answer-meta">
            <span className="meta-strong">Tableau {qa.version}</span>
            <span className="readout">
              {qa.out_of_scope?<>outside VizIntel's scope</>:<>
                {qa.cached?<>from recent research · </>:qa.duration!=null&&<>answered in <b>{qa.duration}s</b> · </>}
                <b>{trustedCount}</b> trusted · <b>{cites.length-trustedCount}</b> open {cites.length===1?'source':'sources'}
              </>}
            </span>
          </div>
          <CopyButton getText={()=>plainAnswer(qa,qa.overview||qa.release_list?rel:null,commDone)}/>
        </header>

        {qa.out_of_scope
          ?<p className="scope-note"><Icon name="info"/><span>{qa.answer}</span></p>
          :qa.community_only&&qa.community?(Array.isArray(qa.community.findings)
            ?<OpenWebReport state={qa.community} inline/>
            :<><BriefView brief={qa.brief}/><CommunityPanel state={{status:'done',...qa.community,sections:[],summary:[]}} inline/></>)
          :qa.brief?<BriefView brief={qa.brief} patch={patch}/>:<FormattedAnswer text={qa.answer}/>}

        {(qa.overview||qa.release_list)&&(
          <ReleaseTimeline family={family} rel={rel} asked={qa.version!==family?qa.version:null} disabled={disabled}
            onRetry={()=>onRetryReleases(family)}
            onPick={v=>onFollowUp(v,`What changed in Tableau ${v}? Give a short summary of its fixes and any known issues.`)}/>
        )}

        {showComm&&<CommunityPanel state={comm} disabled={disabled} onLoad={onLoadCommunity} onRetry={onLoadCommunity}/>}

        {cites.length>0&&(
          <details className="sources">
            <summary><span className="section-label">Sources</span><span className="readout">{cites.length}</span><span className="sources-hint">{trustedCount} trusted · {cites.length-trustedCount} open</span></summary>
            <SourceGroups cites={cites}/>
          </details>
        )}

        {followups.length>0&&(
          <section className="followups" aria-label="Suggested follow-up questions">
            <h4 className="section-label">Ask next</h4>
            <div className="followup-row">
              {followups.map((f,fi)=>(
                <button key={fi} type="button" className="followup" disabled={disabled} onClick={()=>onFollowUp(qa.version,f)}>
                  <span>{f}</span><Icon name="arrow"/>
                </button>
              ))}
            </div>
          </section>
        )}
      </div>
    </article>
  );
}

function ThinkingTurn({question,version,elapsed,onStop}){
  return (
    <article className="turn" aria-busy="true">
      <div className="query">
        <span className="query-mark" aria-hidden="true">Q··</span>
        <h3 className="query-text">{question}</h3>
      </div>
      <div className="answer-panel thinking" role="status" aria-live="polite">
        <Radar mode="scan" className="radar-thinking" size={92}/>
        <div className="thinking-copy">
          <p className="thinking-title">Researching Tableau {version}</p>
          <p className="thinking-sub">Checking official release notes, Known Issues and security advisories. Usually 15–40 seconds.</p>
          <div className="thinking-foot">
            <span className="readout elapsed" aria-label={`${elapsed} seconds elapsed`}>{String(elapsed).padStart(2,'0')}s</span>
            <button type="button" className="ghost-btn" onClick={onStop}><Icon name="stop"/><span>Stop</span></button>
          </div>
        </div>
      </div>
    </article>
  );
}

/* ---------- app ---------- */

/* ---------- sign-in (on in WizarD, off for local runs) ---------- */
// Page links must carry the WizarD path prefix; <base> (set by the server) supplies it.
const appUrl=path=>new URL(path,document.baseURI).href;
const AUTH_ERRORS={
  denied:'Sign-in was cancelled.',
  expired:'Your sign-in took too long. Try again.',
  failed:"We couldn't sign you in with Microsoft. Try again.",
  not_configured:"Microsoft sign-in isn't set up for this deployment yet. Contact your administrator.",
  ticket:"We couldn't sign you in from the WizarD Portal. Use Microsoft sign-in below.",
};

function MicrosoftLogo(){
  return (
    <svg className="ms-logo" viewBox="0 0 21 21" aria-hidden="true">
      <rect x="1" y="1" width="9" height="9" fill="#f25022"/><rect x="11" y="1" width="9" height="9" fill="#7fba00"/>
      <rect x="1" y="11" width="9" height="9" fill="#00a4ef"/><rect x="11" y="11" width="9" height="9" fill="#ffb900"/>
    </svg>
  );
}

function SignIn({error,busy,configured}){
  return (
    <main className="signin" id="main">
      <section className="signin-card" aria-labelledby="signin-title">
        <Radar mode={busy?'scan':'idle'} size={72} className="signin-radar"/>
        <p className="section-label">Tableau release intelligence</p>
        <h1 id="signin-title" className="signin-title">VizIntel</h1>
        <p className="signin-sub">New features, known issues, fixes and what users are saying, for any Tableau release.</p>
        {busy?<p className="signin-busy" role="status">Signing you in…</p>:<>
          {error&&<p className="signin-error" role="alert">{AUTH_ERRORS[error]||AUTH_ERRORS.failed}</p>}
          <a className="signin-btn" href={appUrl('api/auth/login')} aria-disabled={configured===false||undefined}>
            <MicrosoftLogo/><span>Continue with Microsoft</span>
          </a>
          <p className="signin-note">Use your organisation's Microsoft account.</p>
        </>}
      </section>
    </main>
  );
}

function Root(){
  const [auth,setAuth]=useState(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState(()=>new URLSearchParams(location.search).get('auth_error')||'');
  useEffect(()=>{
    let alive=true;
    const params=new URLSearchParams(location.search);
    const ticket=params.get('ticket');
    if(params.has('ticket')||params.has('auth_error')){       // keep one-time values out of history and bookmarks
      params.delete('ticket'); params.delete('auth_error');
      history.replaceState(null,'',location.pathname+(params.toString()?`?${params}`:'')+location.hash);
    }
    const loadMe=()=>fetch('/api/auth/me',{cache:'no-store'}).then(r=>r.ok?r.json():{enabled:false,authenticated:true}).catch(()=>({enabled:false,authenticated:true}));
    (async()=>{
      let me=await loadMe();
      if(me.enabled&&!me.authenticated&&ticket&&me.ticket){
        setBusy(true);
        const r=await fetch('/api/auth/validate-sso',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ticket})}).catch(()=>null);
        if(r?.ok) me=await loadMe(); else setError('ticket');
        setBusy(false);
      }
      if(alive) setAuth(me);
    })();
    // A session can end while the page is open: any API call refused with 401 brings back the sign-in screen.
    const original=window.fetch;
    window.fetch=async(...args)=>{
      const res=await original(...args);
      if(res.status===401&&String(args[0]?.url||args[0]).includes('/api/')&&!String(args[0]).includes('/api/auth/'))
        setAuth(a=>a&&a.enabled?{...a,authenticated:false,user:null}:a);
      return res;
    };
    return ()=>{ alive=false; window.fetch=original; };
  },[]);
  if(!auth) return <main className="signin" id="main"><p className="signin-busy" role="status">{busy?'Signing you in…':'Loading VizIntel…'}</p></main>;
  if(auth.enabled&&!auth.authenticated) return <SignIn error={error} busy={busy} configured={auth.configured}/>;
  return <App user={auth.enabled?auth.user:null}/>;
}

function UserCard({user}){
  const initials=(user.name||user.email||'?').split(/[\s@.]+/).filter(Boolean).slice(0,2).map(w=>w[0].toUpperCase()).join('');
  return (
    <div className="user-card">
      <span className="user-avatar" aria-hidden="true">{initials}</span>
      <div className="user-meta">
        <p className="user-name">{user.name}</p>
        {user.email&&<p className="user-email">{user.email}</p>}
      </div>
      <a className="user-signout" href={appUrl('api/auth/logout')} title="Sign out" aria-label="Sign out"><Icon name="logout"/></a>
    </div>
  );
}

function App({user}){
  const [saved]=useState(loadChat);
  const [version,setVersion]=useState(saved?.version||'');
  const [qaList,setQaList]=useState(saved?.qaList||[]);
  const [releases,setReleases]=useState(saved?.releases||{});
  const [community,setCommunity]=useState(saved?.community||{});
  const communityRef=useRef(community);
  communityRef.current=community;
  const [asking,setAsking]=useState(false);
  const [askError,setAskError]=useState(null);
  const [pending,setPending]=useState(null);
  const [elapsed,setElapsed]=useState(0);
  const [input,setInput]=useState('');
  const [launch,setLaunch]=useState('');
  const [foundry,setFoundry]=useState(null);
  const [railOpen,setRailOpen]=useState(false);
  const [theme,setTheme]=useState(()=>document.documentElement.dataset.theme||'dark');
  const abortRef=useRef(null);
  const startedRef=useRef(0);
  const feedEndRef=useRef(null);
  const inputRef=useRef(null);
  const launchRef=useRef(null);

  const hasConversation=qaList.length>0||Boolean(pending);
  const sessionVersions=useMemo(()=>[...new Set(qaList.map(q=>q.version).filter(Boolean))],[qaList]);

  useEffect(()=>{
    fetch('/api/foundry',{cache:'no-store'})
      .then(r=>r.ok?r.json():{configured:false,message:'The VizIntel API is not reachable. Start the backend.'})
      .then(setFoundry)
      .catch(()=>setFoundry({configured:false,message:'The VizIntel API is not reachable. Start the backend.'}));
  },[]);

  // The chat stays until the user starts a new one: it survives reloads and version changes.
  useEffect(()=>{
    try{
      if(qaList.length) localStorage.setItem(STORE_KEY,JSON.stringify({version,qaList:qaList.slice(-40),releases,community}));
      else localStorage.removeItem(STORE_KEY);
    }catch{}
  },[version,qaList,releases,community]);

  useEffect(()=>{
    Object.entries(releases).forEach(([fam,r])=>{if(r.status==='stale') loadReleases(fam);});
    Object.entries(community).forEach(([k,r])=>{if(r.status==='stale'){const i=k.indexOf('|');loadCommunity(k.slice(0,i),k.slice(i+1),true);}});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  },[]);

  async function loadReleases(fam,force=false){
    if(!force&&releases[fam]&&releases[fam].status!=='stale'&&releases[fam].status!=='error') return;
    setReleases(prev=>({...prev,[fam]:{status:'loading'}}));
    try{
      const response=await fetch('/api/agent/releases',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version:fam})});
      const data=await response.json();
      if(!response.ok) throw new Error(data.error);
      setReleases(prev=>({...prev,[fam]:{status:'done',...data}}));
    }catch{
      setReleases(prev=>({...prev,[fam]:{status:'error'}}));
    }
  }

  // Community chatter is researched next to the official answer, so it adds no waiting time.
  async function loadCommunity(ver,topicQuestion,force=false){
    const key=commKey(ver,topicQuestion);
    const cur=communityRef.current[key];
    if(!force&&cur&&!['stale','error'].includes(cur.status)) return;
    if(cur?.status==='loading') return;
    communityRef.current={...communityRef.current,[key]:{status:'loading'}};
    setCommunity(prev=>({...prev,[key]:{status:'loading'}}));
    try{
      const response=await fetch('/api/agent/community',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version:ver,question:topicQuestion})});
      const data=await response.json();
      if(!response.ok) throw new Error(data.error);
      setCommunity(prev=>({...prev,[key]:{status:'done',...data}}));
    }catch{
      setCommunity(prev=>({...prev,[key]:{status:'error'}}));
    }
  }

  useEffect(()=>{
    const el=launchRef.current;
    if(!el) return;
    el.style.height='auto';
    if(launch) el.style.height=Math.min(el.scrollHeight,220)+'px';
  },[launch]);

  // Size the question box to its text, and back to one line once it is sent or cleared.
  useEffect(()=>{
    const el=inputRef.current;
    if(!el) return;
    el.style.height='auto';
    if(input) el.style.height=Math.min(el.scrollHeight,168)+'px';
  },[input]);

  function showVersion(v){
    setVersion(v);
    setRailOpen(false);
    const idx=qaList.map(q=>q.version).lastIndexOf(v);
    document.getElementById(`turn-${idx}`)?.scrollIntoView({behavior:'smooth',block:'start'});
  }

  useEffect(()=>{
    document.documentElement.dataset.theme=theme;
    try{localStorage.setItem('vizintel-theme',theme);}catch{}
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content',theme==='dark'?'#070a0b':'#eef2f1');
  },[theme]);

  useEffect(()=>{
    if(!asking) return;
    const t=setInterval(()=>setElapsed(Math.round((performance.now()-startedRef.current)/1000)),1000);
    return ()=>clearInterval(t);
  },[asking]);

  useEffect(()=>{
    if(hasConversation) feedEndRef.current?.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'end'});
  },[qaList.length,pending,askError,hasConversation]);

  useEffect(()=>{
    const onKey=e=>{if(e.key==='Escape') setRailOpen(false);};
    window.addEventListener('keydown',onKey);
    return ()=>window.removeEventListener('keydown',onKey);
  },[]);

  async function ask(targetVersion,questionText='',fresh=false){
    const ver=(targetVersion||version).trim();
    if(!ver||asking) return;
    setVersion(ver);
    setRailOpen(false);
    // Same idea as the server's is_overview(): an empty question, or one made only of briefing words.
    const looksOverview=!questionText.trim()||(/\b(briefing|brief|overview|recap|summary|summari[sz]e)\b/i.test(questionText)&&questionText.trim().split(/\s+/).length<=10);
    const shown=questionText.trim()||`Give me the briefing on Tableau ${ver}`;
    const history=qaList;
    if(looksOverview) loadReleases(familyOf(ver));
    const q=questionText.trim();
    if(looksOverview) loadCommunity(ver,'');
    else if(COMMUNITY_AUTO.test(q)&&!COMMUNITY_ASK.test(q)) loadCommunity(ver,q);
    abortRef.current?.abort();
    const controller=new AbortController();
    abortRef.current=controller;
    startedRef.current=performance.now();
    setAsking(true);
    setAskError(null);
    setElapsed(0);
    setPending({question:shown,version:ver});
    try{
      const lastId=fresh?null:[...history].reverse().find(m=>m.response_id&&m.version===ver)?.response_id||null;
      const response=await fetch('/api/agent/chat',{
        method:'POST',
        signal:controller.signal,
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({
          version:ver,
          question:questionText.trim(),
          previous_response_id:lastId,
          history:history.slice(-4).map(m=>({question:m.question,answer:m.answer})),
        }),
      });
      const result=await response.json().catch(()=>({error:'The API returned an unreadable response.'}));
      if(!response.ok) throw new Error(result.error||'The Foundry agent request failed.');
      const duration=Math.max(1,Math.round((performance.now()-startedRef.current)/1000));
      const {releases:relData,...answer}=result;
      if(answer.release_list&&relData) setReleases(prev=>({...prev,[answer.release_list]:{status:'done',...relData}}));
      const isOverview=Boolean(answer.overview)||!questionText.trim();
      if(isOverview){loadReleases(familyOf(answer.version||ver));loadCommunity(answer.version||ver,'');}
      setQaList(prev=>[...prev,{...answer,version:answer.version||ver,question:shown,duration,overview:isOverview}]);
    }catch(e){
      if(e.name!=='AbortError') setAskError({message:e.message,retry:{version:ver,question:questionText,fresh}});
    }finally{
      if(abortRef.current===controller) abortRef.current=null;
      setAsking(false);
      setPending(null);
    }
  }

  function stop(){
    abortRef.current?.abort();
    abortRef.current=null;
    setAsking(false);
    setPending(null);
  }

  function newResearch(){
    if(qaList.length&&!window.confirm('Start a new chat? The current conversation will be cleared. Use Export first to keep a copy.')) return;
    stop();
    setReleases({});
    setCommunity({});
    setQaList([]);
    setVersion('');
    setAskError(null);
    setInput('');
    setRailOpen(false);
    requestAnimationFrame(()=>launchRef.current?.focus());
  }

  function submitQuestion(e){
    e.preventDefault();
    const text=input.trim();
    if(!text||asking) return;
    const match=text.match(VERSION_RE);
    if(/^20\d{2}\.\d{1,2}(\.\d{1,3})?$/.test(text)){setInput('');ask(text,'',true);return;}  // another version joins the same chat
    const ver=match?.[1]||version.trim();
    if(!ver){
      setAskError({message:'Name a Tableau version first, for example 2026.3, or include it in your question.'});
      return;
    }
    setInput('');
    ask(ver,text,ver!==version.trim());
  }

  function submitLaunch(e){
    e.preventDefault();
    const text=launch.trim();
    const match=text.match(VERSION_RE);
    if(!match){
      setAskError({message:'Enter a Tableau version such as 2026.3 or 2026.3.1.'});
      launchRef.current?.focus();
      return;
    }
    setLaunch('');
    ask(match[1],text===match[1]?'':text,true);
  }

  function exportTranscript(){
    if(!qaList.length) return;
    const md=[`# VizIntel research — Tableau ${sessionVersions.join(', ')}`,`_Exported ${new Date().toLocaleString()} · answers by the Microsoft Foundry agent "${foundry?.agent||'vizintel'}"; review before sharing._`,'']
      .concat(qaList.flatMap((qa,i)=>[`## Q${i+1}. ${qa.question} (Tableau ${qa.version})`,'',plainAnswer(qa,qa.overview||qa.release_list?releases[familyOf(qa.version)]:null,
        community[commKey(qa.version,qa.overview?'':qa.question)]?.status==='done'?community[commKey(qa.version,qa.overview?'':qa.question)]:null),'']))
      .join('\n');
    const a=document.createElement('a');
    a.href=URL.createObjectURL(new Blob([md],{type:'text/markdown'}));
    a.download=`vizintel-tableau-${version||'research'}.md`;
    a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  }

  // PDF: the browser's print dialog ("Save as PDF") turns the chat into a client report. The print layout is light,
  // shows every section expanded, adds a cover header and hides the app's controls.
  function exportPdf(){
    if(!qaList.length) return;
    const root=document.documentElement;
    const before={theme:root.dataset.theme,title:document.title};
    const closed=[...document.querySelectorAll('.feed details:not([open])')];
    const stamp=new Date().toISOString().slice(0,10);
    closed.forEach(d=>{d.open=true;});
    root.dataset.theme='light'; root.dataset.print='report';
    document.title=`VizIntel report - Tableau ${sessionVersions.join(', ')} - ${stamp}`;   // the PDF's default file name
    const restore=()=>{
      closed.forEach(d=>{d.open=false;});
      root.dataset.theme=before.theme; delete root.dataset.print;
      document.title=before.title;
      removeEventListener('afterprint',restore);
    };
    addEventListener('afterprint',restore);
    setTimeout(()=>window.print(),60);   // let the expanded sections lay out first
  }

  const agentOk=foundry?.configured;
  const errorNotice=askError&&(
    <div className="notice notice-error" role="alert">
      <div>
        <strong>That didn't work.</strong> {askError.message}
      </div>
      {askError.retry&&(
        <button type="button" className="ghost-btn" onClick={()=>ask(askError.retry.version,askError.retry.question,askError.retry.fresh)}>
          <Icon name="retry"/><span>Try again</span>
        </button>
      )}
    </div>
  );
  const starterVersion=version||SAMPLE_VERSIONS[0];

  return (
    <div className={'shell'+(railOpen?' rail-open':'')}>
      <a className="skip-link" href={hasConversation?'#question':'#launch'}>{hasConversation?'Skip to the question box':'Skip to the version box'}</a>

      <header className="mobile-bar">
        <div className="brand">
          <Radar mode="idle" className="brand-mark" size={30}/>
          <span className="brand-name">VizIntel</span>
        </div>
        <button type="button" className="icon-btn" aria-label={railOpen?'Close menu':'Open menu'} aria-expanded={railOpen} aria-controls="rail" onClick={()=>setRailOpen(o=>!o)}>
          <Icon name={railOpen?'x':'menu'}/>
        </button>
      </header>
      <div className="rail-scrim" onClick={()=>setRailOpen(false)} aria-hidden="true"/>

      <aside className="rail" id="rail" aria-label="Research navigation">
        <div className="brand rail-brand">
          <Radar mode="idle" className="brand-mark" size={34}/>
          <div>
            <span className="brand-name">VizIntel</span>
            <span className="brand-sub">Tableau release intelligence</span>
          </div>
        </div>

        <button type="button" className="new-btn" onClick={newResearch}>
          <Icon name="plus"/><span>New chat</span>
        </button>

        <nav className="rail-section" aria-label="Versions">
          <h2 className="section-label">{sessionVersions.length?'In this chat':'Start with a release'}</h2>
          <ul className="version-list">
            {(sessionVersions.length?sessionVersions:SAMPLE_VERSIONS).map(v=>{
              const count=qaList.filter(q=>q.version===v).length;
              const active=v===version&&hasConversation;
              return (
                <li key={v}>
                  <button
                    type="button"
                    className={'version-item'+(active?' is-active':'')}
                    aria-current={active?'true':undefined}
                    disabled={asking}
                    onClick={()=>sessionVersions.length?showVersion(v):ask(v,'',true)}
                  >
                    <span className="version-dot" aria-hidden="true"/>
                    <span className="version-name">Tableau {v}</span>
                    <span className="readout version-count">{count?`${count} Q`:'brief'}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        </nav>

        <div className="rail-foot">
          {user&&<UserCard user={user}/>}
          <div className={'agent-card'+(agentOk?' is-ok':foundry?' is-off':'')}>
            <span className="agent-dot" aria-hidden="true"/>
            <div>
              <p className="agent-title">{foundry==null?'Checking agent…':agentOk?`Agent ${foundry.agent}`:'Agent not configured'}</p>
              <p className="agent-sub">{agentOk?`Microsoft Foundry · ${foundry.authentication||'Entra ID'}`:foundry?.message||'Microsoft Foundry'}</p>
            </div>
          </div>
          <button
            type="button"
            className="ghost-btn theme-btn"
            onClick={()=>setTheme(t=>t==='dark'?'light':'dark')}
            aria-label={`Switch to ${theme==='dark'?'light':'dark'} theme`}
          >
            <Icon name={theme==='dark'?'sun':'moon'}/><span>{theme==='dark'?'Light':'Dark'} theme</span>
          </button>
        </div>
      </aside>

      <main className="stage" id="main">
        {hasConversation&&(
          <header className="stage-bar">
            <div>
              <p className="section-label">Research chat{sessionVersions.length>1?` · ${sessionVersions.length} versions`:''}</p>
              <h1 className="stage-title">Tableau {version}</h1>
            </div>
            <div className="stage-actions">
              <span className="readout">{qaList.length} {qaList.length===1?'answer':'answers'}</span>
              <button type="button" className="ghost-btn export-pdf" onClick={exportPdf} disabled={!qaList.length}
                      title="Create a PDF report to share (choose Save as PDF in the print dialog)">
                <Icon name="file"/><span>PDF report</span>
              </button>
              <button type="button" className="ghost-btn" onClick={exportTranscript} disabled={!qaList.length} title="Download as a Markdown text file">
                <Icon name="download"/><span>Markdown</span>
              </button>
            </div>
          </header>
        )}

        {hasConversation&&(
          <header className="print-cover" aria-hidden="true" hidden>
            <div className="print-brand"><Radar mode="idle" size={34} className="print-mark"/><span>VizIntel</span><span className="print-tag">Tableau release intelligence</span></div>
            <p className="print-kicker">Release briefing</p>
            <h1 className="print-title">Tableau {sessionVersions.join(' · ')}</h1>
            <dl className="print-meta">
              <div><dt>Prepared</dt><dd>{new Date().toLocaleDateString(undefined,{day:'numeric',month:'long',year:'numeric'})}</dd></div>
              <div><dt>Questions</dt><dd>{qaList.length}</dd></div>
              <div><dt>Research</dt><dd>Microsoft Foundry agent "{foundry?.agent||'vizintel'}"</dd></div>
            </dl>
            <p className="print-note">Official findings come from Tableau release notes and Salesforce Known Issues. Open-source findings are user reports and are labelled as such. Every finding links to its source.</p>
          </header>
        )}
        <div className={'feed'+(hasConversation?'':' is-welcome')}>
          {!hasConversation&&(
            <section className="welcome" aria-labelledby="welcome-title">
              <div className="welcome-field" aria-hidden="true"/>
              <div className="welcome-copy">
                <p className="kicker">Release radar · Microsoft Foundry agent</p>
                <h1 id="welcome-title" className="display">Know the release before you upgrade.</h1>
                <p className="deck">
                  Name a Tableau version. VizIntel's research agent reads the official release notes and Salesforce Known Issues,
                  then answers in plain language with every source linked.
                </p>

                <form className="launcher" onSubmit={submitLaunch}>
                  <label htmlFor="launch" className="launcher-label">Tableau version</label>
                  <div className="launcher-row">
                    <textarea
                      id="launch"
                      ref={launchRef}
                      rows={1}
                      className={'launcher-input'+(/\s/.test(launch.trim())?' is-question':'')}
                      autoComplete="off"
                      placeholder="2026.3"
                      value={launch}
                      onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();submitLaunch(e);}}}
                      onChange={e=>{setLaunch(e.target.value);if(askError&&!askError.retry) setAskError(null);}}
                      aria-describedby="launch-hint"
                      aria-invalid={askError&&!askError.retry?'true':undefined}
                    />
                    <button type="submit" className="primary-btn" disabled={asking}>
                      <span>Research release</span><Icon name="arrow"/>
                    </button>
                  </div>
                  <p id="launch-hint" className="launch-hint">A version such as 2026.3 or 2026.3.1, or a full question that names one.</p>
                </form>
                {errorNotice}

                <div className="quick">
                  <span className="section-label">Recent releases</span>
                  <div className="chip-row">
                    {SAMPLE_VERSIONS.map(v=>(
                      <button key={v} type="button" className="chip" disabled={asking} onClick={()=>ask(v,'',true)}>
                        <span className="readout">{v}</span>
                      </button>
                    ))}
                  </div>
                </div>

                <ul className="starter-list" aria-label="Example questions">
                  {STARTERS.map((s,i)=>{
                    const q=s(starterVersion);
                    return (
                      <li key={i} style={{'--i':i}}>
                        <button type="button" className="starter" disabled={asking} onClick={()=>ask(starterVersion,q,true)}>
                          <span className="starter-num readout" aria-hidden="true">0{i+1}</span>
                          <span className="starter-text">{q}</span>
                          <Icon name="arrow"/>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </div>

              <figure className="welcome-radar">
                <Radar mode="intro" rings={SAMPLE_VERSIONS} className="radar-hero"/>
                <figcaption className="readout">Each answer lands as a blip per cited source.</figcaption>
              </figure>

              {foundry&&!agentOk&&(
                <div className="notice notice-warn welcome-notice" role="status">
                  <strong>Foundry agent not configured.</strong> {foundry.message}
                </div>
              )}
            </section>
          )}

          {qaList.map((qa,i)=>(
            <AnswerTurn key={i} qa={qa} index={i} disabled={asking} onFollowUp={(v,f)=>ask(v||version,f,false)}
              rel={releases[familyOf(qa.version)]} onRetryReleases={fam=>loadReleases(fam,true)}
              comm={community[commKey(qa.version,qa.overview?'':qa.question)]}
              onLoadCommunity={()=>loadCommunity(qa.version,qa.overview?'':qa.question,true)}/>
          ))}

          {pending&&<ThinkingTurn question={pending.question} version={pending.version} elapsed={elapsed} onStop={stop}/>}

          {hasConversation&&errorNotice}
          <div ref={feedEndRef} className="feed-end"/>
        </div>
        {hasConversation&&<JumpRail qaList={qaList}/>}

        {hasConversation&&(
          <form className={'composer'+(asking?' is-working':'')} onSubmit={submitQuestion} aria-busy={asking||undefined}>
            <label htmlFor="question" className="visually-hidden">Ask a question about Tableau {version}</label>
            <span className="composer-version readout" aria-hidden="true">{version||'—'}</span>
            <textarea
              id="question"
              ref={inputRef}
              rows={1}
              value={input}
              onChange={e=>setInput(e.target.value)}
              onKeyDown={e=>{
                if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();submitQuestion(e);}
              }}
              placeholder={asking?`Researching Tableau ${pending?.version||version}… press Stop to cancel`:'Ask a follow-up, or type another version…'}
            />
            {asking
              ?<button type="button" className="stop-btn" onClick={stop} aria-label="Stop the current answer">
                <span className="stop-ring" aria-hidden="true"><Icon name="stop"/></span><span>Stop</span>
              </button>
              :<button type="submit" className="send-btn" disabled={!input.trim()} aria-label="Send question"><Icon name="up"/></button>}
          </form>
        )}
      </main>
    </div>
  );
}

createRoot(document.getElementById('root')).render(<Root/>);
