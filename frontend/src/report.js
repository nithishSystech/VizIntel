// Client report: a standalone document built from the chat's data (not a screenshot of the UI).
// Clients receive this PDF, never the app, so it must explain itself: what was asked (input), what was found (output)
// and where every finding came from (sources, with full links and how they were collected).

const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const safeUrl = u => /^https?:\/\//i.test(String(u || '')) ? String(u) : '';
const link = (url, text) => safeUrl(url) ? `<a href="${esc(url)}">${esc(text || url)}</a>` : esc(text || '');
const fmtDate = (d, withTime) => {
  const t = d ? new Date(d) : null;
  if (!t || isNaN(t)) return '';
  return t.toLocaleString(undefined, withTime ? {day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit'}
                                              : {day: 'numeric', month: 'long', year: 'numeric'});
};

const TONE = [
  [/^(ga|fixed|resolved|positive|available|info)$/i, 'ok'],
  [/^(open|critical|high|investigating|removed|deprecated)$/i, 'bad'],
  [/^(beta|preview|workaround|medium|change|reported|common|limited)$/i, 'warn'],
];
const tag = t => t ? `<span class="tag ${(TONE.find(([re]) => re.test(String(t).trim())) || [, 'neutral'])[1]}">${esc(t)}</span>` : '';

const RELEVANCE = {exact: 'This exact version', family: 'Same release family', year: 'Same release year', related: 'Related (other version)'};
const SECTION_INTRO = {
  new: 'Features and changes introduced in this release.',
  issue: 'Known issues reported by Salesforce and important fixes in this release.',
  security: 'Security fixes, vulnerabilities and compatibility or requirement changes.',
};

// ---------- questions as a person would ask them ----------
// The agent's suggested follow-ups often read like offers from the assistant ("Want the top business impacts?").
// The report (and the app's chips) show each one as the user asking: "What are the key business impacts of Tableau 2026.3?"
const PREAMBLE = /^(?:(?:so|ok|okay|and|also|now|great|thanks)[,!.\s]+)*/i;
const OFFER = /^(?:do you (?:want|need)|would you like|want|need|interested in|(?:shall|should|can) i (?:show|list|give|share)(?: you)?)\s+(?:to (?:see|know(?: about)?|hear about)\s+)?/i;
const ASKING = /^(?:what|what's|which|how|why|when|where|who|is|are|does|do|did|can|could|should|will|would|has|have|was|were)\b/i;
const COMMAND = /^(?:please\s+)?(?:show|give|list|summari[sz]e|explain|tell|compare|describe|walk me through|share)\b/i;
const TOPIC_LEAD = /^(?:(?:the|a|an|all|any|some|more|me|top|key|main|biggest|major|most important)\s+)*/i;
const STANDARD_QUESTIONS = [
  [/^business (?:impacts?|value|benefits?)(?: of (?:this|the) (?:release|upgrade|version))?$/i, v => `What are the key business impacts of Tableau ${v}?`],
  [/^(?:known )?issues?(?: and fixes)?(?: to (?:watch|expect))? (?:after|when|post|while|during) (?:the )?upgrad\w*$/i, v => `Which known issues should we expect after upgrading to Tableau ${v}?`],
  [/^known issues?(?: and fixes)?$/i, v => `What are the known issues and fixes in Tableau ${v}?`],
  [/^(?:upgrade )?risks?(?: of upgrading| when upgrading| for (?:the )?upgrade)?$/i, v => `What are the main risks of upgrading to Tableau ${v}?`],
  [/^security(?: changes| fixes| updates| advisories| issues)?$/i, v => `What security changes are in Tableau ${v}?`],
  [/^(?:new features|what'?s new|features)(?: in (?:this|the) release)?$/i, v => `What's new in Tableau ${v}?`],
  [/^(?:recommendations?|next steps)$/i, v => `What do you recommend we do for Tableau ${v}?`],
  [/^(?:deprecated features|deprecations|removed features)$/i, v => `Which features are deprecated or removed in Tableau ${v}?`],
  [/^(?:changes?|what changed)$/i, v => `What changed in Tableau ${v}?`],
];
const ask = t => t.charAt(0).toUpperCase() + t.slice(1) + '?';

export function naturalQuestion(qa) {
  const v = qa.version || '';
  const q = String(qa.question || '').replace(/\s+/g, ' ').trim();
  if (qa.overview || !q || /^(?:(?:please\s+)?(?:give|show)(?: me)?\s+)?(?:the |a )?(?:release )?(?:briefing|overview|summary)(?:[:\s]+(?:(?:on|for|of)\s+)?tableau\s+[\d.]+)?[?!.]*$/i.test(q))
    return `Can you give me the release briefing for Tableau ${v}?`;
  let body = q.replace(/[?!.\s]+$/, '').replace(PREAMBLE, '').replace(/[,\s]+(?:please|for me|thanks)$/i, '');
  const offered = OFFER.test(body);
  if (offered) body = body.replace(OFFER, '');
  else if (ASKING.test(body)) return ask(body);                        // already a question in the user's voice
  const topic = body.replace(TOPIC_LEAD, '');
  const standard = STANDARD_QUESTIONS.find(([re]) => re.test(topic));
  if (standard) return standard[1](v);
  if (offered) return ask(`can you show me ${body.replace(/^(?:top|main|biggest)\s+/i, 'the key ')}`);
  if (COMMAND.test(body)) return ask(`can you ${body.replace(/^please\s+/i, '').replace(/^./, c => c.toLowerCase())}`);
  return ask(`can you tell me about ${/^(?:the|a|an|any|some|all)\s/i.test(body) ? '' : 'the '}${body.replace(/^./, c => c.toLowerCase())}`);
}

// ---------- source register: every link in the report gets one number ----------
function makeRegister() {
  const list = [], index = new Map();
  return {
    list,
    add(url, title, kind, site, usedIn) {
      const u = safeUrl(url);
      if (!u) return '';
      let n = index.get(u);
      if (!n) {
        list.push({url: u, title: title || u, kind: kind === 'trusted' ? 'Official' : 'Open source', site: site || hostOf(u), used: new Set()});
        n = list.length;
        index.set(u, n);
      }
      if (usedIn) list[n - 1].used.add(usedIn);
      return n;
    },
  };
}
function hostOf(u) { try { return new URL(u).hostname.replace(/^www\./, ''); } catch { return ''; } }
const refMark = n => n ? `<span class="ref" title="Source S${n} in the source register">S${n}</span>` : '';

// ---------- sections ----------
function briefSection(sec, reg, where) {
  const items = (sec.items || []).filter(i => i && (i.title || i.detail));
  if (!items.length) return '';
  const rows = items.map(i => {
    const n = reg.add(i.url, i.title, 'trusted', '', where);
    const action = i.note ? esc(i.note) : '<span class="muted">—</span>';
    return `<tr><td class="strong">${esc(i.title)}${refMark(n)}</td><td>${esc(i.detail)}</td><td>${tag(i.tag)}</td>
      <td class="mono">${esc(String(i.ref || '').replace(/[\s,;/|]+$/, '')) || '<span class="muted">—</span>'}</td><td>${action}</td></tr>`;
  }).join('');
  return `<section class="block">
    <h4>${esc(sec.title)} <span class="count">${items.length}</span></h4>
    <p class="intro">${esc(sec.note ? `${SECTION_INTRO[sec.kind] || ''} ${sec.note}.` : SECTION_INTRO[sec.kind] || '')}</p>
    <table class="grid"><thead><tr><th style="width:20%">Item</th><th>What it means</th><th style="width:11%">Status</th>
      <th style="width:13%">Reference</th><th style="width:24%">Action or workaround</th></tr></thead><tbody>${rows}</tbody></table>
  </section>`;
}

function releasesSection(rel, reg, where) {
  if (!rel || rel.status !== 'done' || !(rel.releases || []).length) return '';
  (rel.citations || []).forEach(c => reg.add(c.source_url, c.source_title, c.kind || 'trusted', c.site, where));
  const rows = rel.releases.map(r => `<tr><td class="strong mono">${esc(r.title)}</td><td>${esc(r.tag)}</td><td>${esc(r.detail)}</td></tr>`).join('');
  return `<section class="block">
    <h4>Maintenance releases <span class="count">${rel.releases.length}</span></h4>
    <p class="intro">${esc(rel.headline || '')}</p>
    <table class="grid"><thead><tr><th style="width:16%">Release</th><th style="width:14%">Date</th><th>What changed</th></tr></thead><tbody>${rows}</tbody></table>
  </section>`;
}

function answerOutput(qa, rel, reg, where) {
  const b = qa.brief;
  (qa.citations || []).forEach(c => reg.add(c.source_url, c.source_title, c.kind, c.site, where));
  if (!b) {
    return `<div class="answer-text">${esc(qa.answer || '').split(/\n{2,}/).map(p => `<p>${p.replace(/\n/g, '<br/>')}</p>`).join('')}</div>`;
  }
  const summary = (b.summary || []).length ? `<ul class="bullets">${b.summary.map(s => `<li>${esc(s)}</li>`).join('')}</ul>` : '';
  const sections = (b.sections || []).map(s => briefSection(s, reg, where)).join('');
  const rec = b.recommendation ? `<div class="callout"><p class="callout-label">Recommendation</p><p>${esc(b.recommendation)}</p></div>` : '';
  return `<p class="headline">${esc(b.headline || qa.answer || '')}</p>${summary}${rec}${sections}${releasesSection(rel, reg, where)}`;
}

function answerSources(qa, rel, reg) {
  const cites = [...(qa.citations || []), ...((rel && rel.status === 'done' && rel.citations) || [])];
  const seen = new Set();
  const rows = cites.filter(c => safeUrl(c.source_url) && !seen.has(c.source_url) && seen.add(c.source_url)).map(c => {
    const n = reg.add(c.source_url, c.source_title, c.kind, c.site);
    return `<li><span class="src-n">S${n}</span> ${c.kind === 'trusted' ? '<span class="tag ok">Official</span>' : '<span class="tag neutral">Open source</span>'}
      <span class="src-title">${esc(c.source_title || c.site || hostOf(c.source_url))}</span><br/><span class="url">${link(c.source_url)}</span></li>`;
  }).join('');
  return rows ? `<section class="block"><h4>Sources used for this answer</h4><ul class="src-list">${rows}</ul></section>` : '';
}

function openWeb(comm, reg, version) {
  if (!comm || comm.status !== 'done') return '';
  const where = `Open-web report ${version}`;
  const F = comm.findings || [];
  const nums = F.map(f => reg.add(f.url, f.thread || f.topic, f.confirmed ? 'trusted' : 'community', f.site, where));
  const kp = (comm.key_points || []).map(k => `<li>${esc(k.text)} ${(k.refs || []).map(r => `<span class="fref">#${r}</span>`).join(' ')}</li>`).join('');
  const themes = (comm.themes || []).map(t => {
    const rows = (t.refs || []).map(r => {
      const f = F[r - 1]; if (!f) return '';
      return `<tr><td class="mono">#${r}</td>
        <td><span class="strong">${esc(f.topic)}</span><br/>${esc(f.detail)}${f.workaround ? `<br/><span class="muted">Workaround: ${esc(f.workaround)}</span>` : ''}</td>
        <td>${tag(f.status)}<br/><span class="small">${esc(f.product)}</span></td>
        <td class="small">${esc(RELEVANCE[f.relevance] || f.relevance || '')}</td>
        <td class="small"><span class="strong">${esc(f.source_name || f.site)}</span>${f.priority ? ` · ${esc(f.priority)}` : ''}<br/>
          ${esc([f.site, f.date, f.engagement].filter(Boolean).join(' · '))}<br/>${link(f.url, f.thread || 'Open thread')}${refMark(nums[r - 1])}</td></tr>`;
    }).join('');
    return `<section class="block">
      <h4>${esc(t.title)}${t.confirmed ? ' <span class="tag ok">Official · confirmed</span>' : ''} <span class="count">${(t.refs || []).length}</span></h4>
      ${t.summary ? `<p class="intro">${esc(t.summary)}</p>` : ''}
      <table class="grid"><thead><tr><th style="width:5%">#</th><th>Finding and what users report</th><th style="width:13%">Status</th>
        <th style="width:12%">Matches</th><th style="width:27%">Where it was found</th></tr></thead><tbody>${rows}</tbody></table></section>`;
  }).join('');
  const col = comm.collection || {};
  const crows = (col.searches || []).map(s => `<tr><td>${esc(s.priority)}</td><td><span class="strong">${esc(s.name)}</span><br/><span class="small">${esc(s.data || '')}</span></td>
      <td class="small">${esc(s.method)}</td><td class="small mono">${esc(s.query || s.note || '—')}</td>
      <td>${s.status === 'ok' ? `<span class="strong">${s.found ?? 0}</span>` : `<span class="tag neutral">${esc({official: 'In official answer', 'not connected': 'Not connected', 'not configured': 'Not configured', 'timed out': 'Timed out', failed: 'Failed'}[s.status] || s.status)}</span>`}</td></tr>`).join('');
  return `<h3>Open-web report: what users are saying about Tableau ${esc(version)}</h3>
    <p class="intro">Collected ${esc(fmtDate(col.collected_at || comm.checked_at, true))} in ${esc(col.seconds ?? '')} seconds by the Microsoft Foundry agent.
      Findings from forums, GitHub, Stack Overflow, blogs and videos are <b>user reports</b>; only items marked <b>Official · confirmed</b> are Salesforce records.</p>
    <div class="stats">
      <div><span>${F.length}</span>findings</div><div><span>${col.threads ?? F.length}</span>threads and articles</div>
      <div><span>${(col.sites || []).length || '—'}</span>sites</div><div><span>${col.sources_used ?? '—'}</span>sources with findings</div>
    </div>
    ${comm.overall ? `<p class="headline">${esc(comm.overall)}</p>` : ''}
    ${kp ? `<section class="block"><h4>Key takeaways</h4><ol class="bullets">${kp}</ol><p class="small muted">#n refers to the numbered findings below.</p></section>` : ''}
    ${themes}
    ${crows ? `<section class="block"><h4>How the open-web information was collected</h4>
      <table class="grid"><thead><tr><th style="width:6%">Priority</th><th style="width:24%">Source</th><th style="width:15%">Method</th><th>Searches run</th><th style="width:11%">Findings</th></tr></thead>
      <tbody>${crows}</tbody></table></section>` : ''}`;
}

// ---------- the document ----------
export function buildReport({qaList, releaseFor, communityFor, agent, client}) {
  const reg = makeRegister();
  const versions = [...new Set(qaList.map(q => q.version).filter(Boolean))];
  const now = new Date();
  const asked = qaList.map((qa, i) => `<tr><td class="mono">Q${i + 1}</td><td>${esc(naturalQuestion(qa))}</td>
      <td class="mono">${esc(qa.version)}</td><td class="small">${esc(fmtDate(qa.answered_at, true))}</td></tr>`).join('');

  const summaries = versions.map(v => {
    const qa = qaList.find(q => q.version === v && q.brief) || qaList.find(q => q.version === v);
    const b = qa?.brief, comm = communityFor(qa);
    const counts = (b?.sections || []).map(s => `<div><span>${(s.items || []).length}</span>${esc(s.title)}</div>`).join('');
    return `<section class="block exec">
      <h4>Tableau ${esc(v)}</h4>
      <p class="headline">${esc(b?.headline || qa?.answer?.split('\n')[0] || '')}</p>
      ${counts ? `<div class="stats">${counts}${comm?.status === 'done' ? `<div><span>${(comm.findings || []).length}</span>open-web findings</div>` : ''}</div>` : ''}
      ${(b?.summary || []).length ? `<ul class="bullets">${b.summary.map(s => `<li>${esc(s)}</li>`).join('')}</ul>` : ''}
      ${comm?.overall ? `<p><b>What users are saying:</b> ${esc(comm.overall)}</p>` : ''}
      ${b?.recommendation ? `<div class="callout"><p class="callout-label">Recommendation</p><p>${esc(b.recommendation)}</p></div>` : ''}
    </section>`;
  }).join('');

  const details = qaList.map((qa, i) => {
    const rel = releaseFor(qa), where = `Q${i + 1}`;
    return `<article class="question">
      <h3>Q${i + 1}. ${esc(naturalQuestion(qa))}</h3>
      <table class="kv"><tr><th>Tableau version</th><td class="mono">${esc(qa.version)}</td></tr>
        <tr><th>Answered</th><td>${esc(fmtDate(qa.answered_at, true))} by the Microsoft Foundry agent "${esc(qa.agent || agent)}"</td></tr></table>
      <p class="label">Output</p>
      ${answerOutput(qa, rel, reg, where)}
      ${answerSources(qa, rel, reg)}
    </article>`;
  }).join('');

  const seenComm = new Set();
  const openWebHtml = qaList.map(qa => {
    const comm = communityFor(qa);
    if (!comm || comm.status !== 'done' || seenComm.has(comm)) return '';
    seenComm.add(comm);
    return `<article class="question">${openWeb(comm, reg, qa.version)}</article>`;
  }).join('');

  const official = reg.list.filter(s => s.kind === 'Official').length;
  const register = reg.list.map((s, i) => `<tr><td class="mono">S${i + 1}</td><td>${s.kind === 'Official' ? '<span class="tag ok">Official</span>' : '<span class="tag neutral">Open source</span>'}</td>
      <td><span class="strong">${esc(s.title)}</span><br/><span class="small">${esc(s.site)}</span><br/><span class="url">${link(s.url)}</span></td>
      <td class="small">${esc([...s.used].join(', '))}</td></tr>`).join('');

  const title = `Tableau ${versions.join(', ')} release intelligence report`;
  const n = {s: 1};
  const sec = name => `${n.s++}. ${name}`;
  const hasOpen = Boolean(openWebHtml);

  return {title, html: `<!doctype html><html lang="en"><head><meta charset="utf-8"/><title>${esc(`VizIntel - ${title} - ${now.toISOString().slice(0, 10)}`)}</title>
<style>${REPORT_CSS}</style></head><body>
<section class="cover">
  <div class="brand"><span class="mark"></span>VizIntel <span class="brand-sub">Tableau release intelligence</span></div>
  <p class="kicker">Release intelligence report</p>
  <h1>Tableau ${esc(versions.join(' · '))}</h1>
  <p class="cover-sub">New features, known issues and fixes, security changes, maintenance releases and what users are saying, with every source listed.</p>
  <table class="kv cover-kv">
    ${client ? `<tr><th>Prepared for</th><td>${esc(client)}</td></tr>` : ''}
    <tr><th>Prepared on</th><td>${esc(fmtDate(now))}</td></tr>
    <tr><th>Versions covered</th><td>${esc(versions.join(', '))}</td></tr>
    <tr><th>Questions answered</th><td>${qaList.length}</td></tr>
    <tr><th>Sources cited</th><td>${reg.list.length || '—'} (${official} official, ${reg.list.length - official} open source)</td></tr>
    <tr><th>Research by</th><td>VizIntel research agent on Microsoft Foundry ("${esc(agent)}")</td></tr>
  </table>
  <div class="contents"><p class="label">Contents</p><ol>
    <li>Scope and method</li><li>Executive summary</li><li>Detailed findings</li>${hasOpen ? '<li>What users are saying (open web)</li>' : ''}<li>Source register</li><li>How to read this report</li></ol></div>
</section>

<section class="chapter">
  <h2>${sec('Scope and method')}</h2>
  <p>This report answers the questions below about Tableau ${esc(versions.join(', '))}. Each answer was researched by the VizIntel agent on
    Microsoft Foundry, which reads official Tableau and Salesforce sources and, for the open-web report, public community sources.</p>
  <h4>Input: questions asked</h4>
  <table class="grid"><thead><tr><th style="width:7%">#</th><th>Question</th><th style="width:12%">Version</th><th style="width:22%">Answered</th></tr></thead><tbody>${asked}</tbody></table>
  <h4>Sources consulted</h4>
  <table class="grid"><thead><tr><th style="width:22%">Type</th><th>Sources</th><th style="width:30%">Used for</th></tr></thead><tbody>
    <tr><td><span class="tag ok">Official</span></td><td>Tableau release notes and Help, Salesforce Help and Known Issues, Salesforce security advisories</td><td>New features, known issues, fixes, security, maintenance releases</td></tr>
    <tr><td><span class="tag neutral">Open source</span></td><td>Trailblazer Tableau Community, Reddit, GitHub, Stack Overflow, independent blogs and partner sites, YouTube and public social posts</td><td>What users report: problems, workarounds and reactions</td></tr>
  </tbody></table>
  <p class="small muted">Official information is stated as fact with its reference. Open-source information is reported as what users say and is not confirmed by Tableau or Salesforce.</p>
</section>

<section class="chapter"><h2>${sec('Executive summary')}</h2>${summaries}</section>
<section class="chapter"><h2>${sec('Detailed findings')}</h2><p class="intro">For each question: the input, the full output, and the sources it used. S<i>n</i> marks refer to the source register in section ${hasOpen ? 5 : 4}.</p>${details}</section>
${hasOpen ? `<section class="chapter"><h2>${sec('What users are saying (open web)')}</h2>${openWebHtml}</section>` : ''}

<section class="chapter">
  <h2>${sec('Source register')}</h2>
  <p class="intro">Every source cited in this report, with its full link. "Used in" shows which answer relied on it.</p>
  <table class="grid"><thead><tr><th style="width:7%">Ref</th><th style="width:13%">Type</th><th>Source and link</th><th style="width:20%">Used in</th></tr></thead><tbody>${register || '<tr><td colspan="4">No sources were returned.</td></tr>'}</tbody></table>
</section>

<section class="chapter">
  <h2>${sec('How to read this report')}</h2>
  <table class="grid"><thead><tr><th style="width:24%">Label</th><th>Meaning</th></tr></thead><tbody>
    <tr><td>${tag('GA')}</td><td>Generally available: released and supported.</td></tr>
    <tr><td>${tag('Beta')} ${tag('Preview')}</td><td>Available for testing; may change before general availability.</td></tr>
    <tr><td>${tag('Open')}</td><td>A known issue without a fix yet, or a user report not yet resolved.</td></tr>
    <tr><td>${tag('Fixed')} ${tag('Resolved')}</td><td>Fixed in this release or a maintenance release; resolved by users for open-web items.</td></tr>
    <tr><td>${tag('Workaround')}</td><td>A way to avoid the problem until it is fixed.</td></tr>
    <tr><td>${tag('Reported')}</td><td>Users report it; not confirmed by Tableau or Salesforce.</td></tr>
    <tr><td>Matches</td><td>How closely an open-web finding matches the version: this exact version, the same release family (e.g. 2026.3.x), the same release year, or a related problem reported on another version that can also affect this upgrade.</td></tr>
  </tbody></table>
  <p class="disclaimer">This report was generated by VizIntel on ${esc(fmtDate(now, true))}. It summarises public information at that time; check the linked sources before acting on it. Open-source findings are user reports and are not confirmed by Tableau or Salesforce.</p>
</section>
</body></html>`};
}

// Print the report in an off-screen frame; the browser's "Save as PDF" turns it into the file to share.
export function printReport({title, html}) {
  const frame = document.createElement('iframe');
  frame.setAttribute('aria-hidden', 'true');
  frame.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0;visibility:hidden';
  document.body.appendChild(frame);
  const doc = frame.contentDocument;
  doc.open(); doc.write(html); doc.close();
  const pageTitle = document.title;
  document.title = doc.title;                       // some browsers name the PDF after the top page
  const cleanup = () => { document.title = pageTitle; frame.remove(); };
  frame.contentWindow.addEventListener('afterprint', () => setTimeout(cleanup, 100));
  setTimeout(() => { frame.contentWindow.focus(); frame.contentWindow.print(); setTimeout(() => { if (frame.isConnected) cleanup(); }, 60000); }, 250);
  return title;
}

const REPORT_CSS = `
@page { size: A4; margin: 18mm 15mm 18mm;
  @bottom-left { content: "VizIntel · Tableau release intelligence report"; font: 8pt Segoe UI, Arial, sans-serif; color: #6b7a76; }
  @bottom-right { content: "Page " counter(page) " of " counter(pages); font: 8pt Segoe UI, Arial, sans-serif; color: #6b7a76; } }
@page :first { @bottom-left { content: none; } @bottom-right { content: none; } }
* { box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { margin: 0; font: 9.5pt/1.5 "Segoe UI", Arial, sans-serif; color: #17211f; }
h1, h2, h3, h4 { color: #0b1513; margin: 0; line-height: 1.25; break-after: avoid; }
h2 { font-size: 17pt; padding-bottom: 3mm; margin-bottom: 5mm; border-bottom: 2px solid #00795a; }
h3 { font-size: 12.5pt; margin: 6mm 0 3mm; }
h4 { font-size: 10.5pt; margin: 5mm 0 2mm; }
p { margin: 0 0 2.5mm; }
a { color: #00664c; text-decoration: none; word-break: break-all; }
.chapter { break-before: page; }
.question + .question { margin-top: 9mm; padding-top: 5mm; border-top: 1px solid #d6dfdc; }
.cover { min-height: 250mm; display: flex; flex-direction: column; }
.brand { display: flex; align-items: center; gap: 3mm; font-size: 13pt; font-weight: 700; }
.brand-sub { margin-left: auto; font-size: 8.5pt; font-weight: 400; color: #5b6b67; }
.mark { width: 9mm; height: 9mm; border-radius: 50%; border: 1.5px solid #00795a; box-shadow: inset 0 0 0 2.2mm #fff, inset 0 0 0 2.6mm #00795a; }
.kicker { margin-top: 40mm; font-size: 9pt; letter-spacing: .14em; text-transform: uppercase; color: #00795a; font-weight: 600; }
.cover h1 { font-size: 34pt; letter-spacing: -.02em; margin: 2mm 0 4mm; }
.cover-sub { font-size: 11pt; color: #3f4e4a; max-width: 150mm; margin-bottom: 12mm; }
.cover-kv { width: 120mm; }
.contents { margin-top: auto; padding-top: 8mm; border-top: 1px solid #d6dfdc; }
.contents ol { margin: 1mm 0 0; padding-left: 5mm; columns: 2; }
.label, .callout-label { font-size: 7.5pt; letter-spacing: .12em; text-transform: uppercase; color: #5b6b67; font-weight: 600; margin: 4mm 0 1.5mm; }
.headline { font-size: 11pt; font-weight: 600; color: #0b1513; margin: 1mm 0 3mm; }
.intro { color: #3f4e4a; }
.bullets { margin: 0 0 3mm; padding-left: 5mm; } .bullets li { margin-bottom: 1mm; }
.callout { border-left: 3px solid #00795a; background: #eef6f3; padding: 2.5mm 4mm; margin: 3mm 0 4mm; break-inside: avoid; }
.callout .callout-label { margin-top: 0; color: #00664c; } .callout p:last-child { margin: 0; }
.stats { display: flex; gap: 3mm; margin: 2mm 0 4mm; flex-wrap: wrap; }
.stats div { flex: 1; min-width: 28mm; border: 1px solid #d6dfdc; border-radius: 2mm; padding: 2mm 3mm; font-size: 8pt; color: #5b6b67; }
.stats span { display: block; font-size: 15pt; font-weight: 700; color: #0b1513; }
table { width: 100%; border-collapse: collapse; }
.grid { margin: 1mm 0 3mm; font-size: 8.5pt; }
.grid th { text-align: left; font-size: 7.5pt; letter-spacing: .06em; text-transform: uppercase; color: #5b6b67; background: #f1f5f4; padding: 1.8mm 2mm; border-bottom: 1px solid #c9d4d0; }
.grid td { padding: 2mm; border-bottom: 1px solid #e3e9e7; vertical-align: top; }
.grid tr { break-inside: avoid; }
.kv th { text-align: left; width: 32%; font-weight: 600; color: #5b6b67; padding: 1.2mm 3mm 1.2mm 0; vertical-align: top; font-size: 8.5pt; }
.kv td { padding: 1.2mm 0; }
.kv { margin-bottom: 3mm; }
.tag { display: inline-block; padding: .3mm 1.8mm; border-radius: 3mm; font-size: 7.5pt; font-weight: 600; border: 1px solid; white-space: nowrap; }
.tag.ok { color: #1d5c12; background: #eaf5e4; border-color: #b9dca9; }
.tag.bad { color: #9b1c1c; background: #fdecec; border-color: #f2b8b8; }
.tag.warn { color: #7a4b00; background: #fdf3e0; border-color: #f0d29a; }
.tag.neutral { color: #3f4e4a; background: #f1f5f4; border-color: #cfd9d5; }
.strong { font-weight: 600; color: #0b1513; }
.mono { font-family: Consolas, "Courier New", monospace; font-size: 8pt; }
.small { font-size: 8pt; } .muted { color: #6b7a76; }
.ref { display: inline-block; margin-left: 1mm; padding: 0 1.2mm; font: 600 7pt Consolas, "Courier New", monospace; color: #00664c;
  background: #eef6f3; border: 1px solid #b9d9cd; border-radius: 1mm; vertical-align: 1px; }
.count { display: inline-block; margin-left: 1.5mm; padding: 0 1.8mm; font-size: 8pt; font-weight: 600; color: #3f4e4a;
  background: #f1f5f4; border: 1px solid #d6dfdc; border-radius: 3mm; vertical-align: 1px; }
.fref { display: inline-block; font-size: 7pt; color: #00664c; border: 1px solid #b9d9cd; border-radius: 1mm; padding: 0 1mm; }
.src-list { list-style: none; padding: 0; margin: 0; font-size: 8.5pt; }
.src-list li { padding: 1.5mm 0; border-bottom: 1px solid #e3e9e7; break-inside: avoid; }
.src-n { font-family: Consolas, monospace; font-size: 8pt; color: #00664c; margin-right: 1mm; }
.src-title { font-weight: 600; }
.url { font-size: 7.5pt; }
.block { break-inside: auto; }
.exec { padding-bottom: 3mm; border-bottom: 1px solid #e3e9e7; }
.answer-text p { margin-bottom: 2mm; }
.disclaimer { margin-top: 8mm; padding: 3mm 4mm; background: #f6f8f7; border: 1px solid #e3e9e7; font-size: 8pt; color: #3f4e4a; }
`;
