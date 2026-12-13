// Marketing copy for the GitShield homepage.
//
// Every claim here maps to a capability that exists in the product:
// repository analysis (security, bugs, quality, dependencies), finding
// verification, reports, LogGuard pipeline monitoring, incident detection,
// and stage-aware prioritization.
//
// No invented customers, certifications, benchmarks or prices.

export const brand = {
  name: 'GitShield',
  tagline: 'Security intelligence for every layer of your code.',
  descriptor: 'Repository security · Log intelligence',
}

export const navLinks = [
  { label: 'Security', href: '#security' },
  { label: 'LogGuard', href: '#logguard' },
  { label: 'Coverage', href: '#coverage' },
  { label: 'Workflow', href: '#how-it-works' },
  { label: 'FAQ', href: '#faq' },
]

export const hero = {
  badge: 'Read-only · GitHub repository analysis',
  headline: ['Security intelligence', 'for every layer', 'of your code.'],
  lead:
    'GitShield reads a GitHub repository, runs security, bug, quality and dependency checks, and returns one verified report. LogGuard watches the pipeline that produces your logs, so a missing event becomes an incident with evidence.',
  primaryCta: { label: 'Start scanning', to: '/analysis/new' },
  secondaryCta: { label: 'Open dashboard', to: '/dashboard' },
  note: 'No write access · No agent to install · Reports kept as JSON and Markdown',
}

// The strip under the hero. These are real capabilities, not customer logos.
export const capabilities = [
  { icon: 'repo', label: 'Repository analysis', meta: 'fetch → scan → verify' },
  { icon: 'scan', label: 'Static scanning', meta: 'security · bugs · quality' },
  { icon: 'logs', label: 'LogGuard', meta: 'pipeline · incidents' },
  { icon: 'report', label: 'Reports', meta: 'JSON · Markdown' },
]

export const security = {
  eyebrow: 'Repository security',
  title: 'Every repository, checked the same way, every time.',
  lead:
    'GitShield fetches the default branch, plans the analysis, runs each detector, then merges the results into one de-duplicated report.',
  items: [
    {
      num: '01',
      label: 'Vulnerabilities',
      title: 'Finding tied to a file and a line',
      body:
        'Deterministic scanners look for hardcoded credentials, unsafe calls and weak defaults. Optional AI review adds context around what a scanner flags.',
      art: 'lock',
    },
    {
      num: '02',
      label: 'Code quality',
      title: 'Risky patterns beside security',
      body:
        'Duplicates collapse into one finding. Each item carries a severity, a confidence score and a suggested fix, so one review covers both.',
      art: 'shield',
    },
    {
      num: '03',
      label: 'Dependencies',
      title: 'The manifest, read closely',
      body:
        'Manifests are parsed to show the packages you declare, the ranges that are loose, and where supply-chain review should start.',
      art: 'grid',
    },
  ],
}

export const logguard = {
  eyebrow: 'Log intelligence',
  title: 'Know when the logs stop arriving.',
  lead:
    'Dashboards fail quietly. LogGuard compares what each pipeline stage should have produced with what actually arrived, then turns the gap into an incident with the evidence attached.',
  disclosure: 'Illustrative stages. Counts are placeholders.',
  rows: [
    { sev: 'HARD', title: 'Audit event missing', meta: 'audit → index' },
    { sev: 'WARN', title: 'Batch arrived partially', meta: 'filter → audit' },
    { sev: 'OK', title: 'Ingest batch verified', meta: 'ingest → normalize' },
    { sev: 'OK', title: 'Normalize batch verified', meta: 'normalize → filter' },
  ],
  stages: [
    { name: 'ingest', state: 'ok' },
    { name: 'normalize', state: 'ok' },
    { name: 'filter', state: 'gap' },
    { name: 'audit', state: 'missing' },
  ],
  bullets: [
    'Pipeline health with expected and observed counts for every stage.',
    'Missing-log detection across batches, not just a green dashboard.',
    'Incidents with collected evidence and a root-cause explanation.',
  ],
}

export const workflow = {
  eyebrow: 'How it works',
  title: 'One request. One report.',
  lead:
    'Start an analysis with the repository owner and name. GitShield resolves the default branch, scans the source, verifies each finding, and stores the report.',
  request: [
    { t: 'POST /analysis/start', tone: 'accent' },
    { t: '{' },
    { t: '  "owner": "octocat",', tone: 'key' },
    { t: '  "name": "hello-world",', tone: 'key' },
    { t: '  "branch": "main"', tone: 'key' },
    { t: '}' },
  ],
  report: [
    { t: '202 accepted', tone: 'accent' },
    { t: '{' },
    { t: '  "id": "run_…",', tone: 'key' },
    { t: '  "status": "running"', tone: 'key' },
    { t: '}' },
    { t: 'GET /reports/{id} → findings, summary, recommendations', tone: 'dim' },
  ],
  cards: [
    {
      label: '// Read only',
      title: 'No write access',
      body:
        'GitShield reads the default branch and the files it needs. It never pushes, comments or changes a repository.',
    },
    {
      label: '// No install',
      title: 'Public or private',
      body:
        'Paste a GitHub URL or an owner/repo pair. Private repositories need a token on the backend; credentials never reach the browser.',
    },
    {
      label: '// Durable',
      title: 'Reports outlive the run',
      body:
        'Results are stored as JSON and rendered as Markdown, with a severity breakdown and ordered recommendations.',
    },
  ],
}

export const coverage = {
  eyebrow: 'Coverage',
  title: 'One platform. Three kinds of evidence.',
  lead:
    'Every analysis returns findings with evidence, and every log check returns the stage where the gap started. Pick the surface you need first.',
  plans: [
    {
      icon: 'scan',
      name: 'Scan',
      tag: 'Repository',
      description: 'Source, dependencies and risky patterns.',
      title: 'Scan',
      items: [
        'Security, bug, quality and dependency detectors',
        'Findings tied to a file, a line and a code excerpt',
        'Verification marks each finding likely, uncertain or rejected',
        'One de-duplicated report per run',
      ],
      cta: { label: 'Start scanning', to: '/analysis/new' },
    },
    {
      icon: 'logs',
      name: 'Watch',
      tag: 'Pipeline',
      description: 'Expected versus observed, stage by stage.',
      title: 'Watch',
      items: [
        'Pipeline health for every stage and batch',
        'Log disappearance detection across batch boundaries',
        'Pipeline discrepancy views with the broken transition',
        'Incidents with evidence and a root-cause explanation',
      ],
      cta: { label: 'Open LogGuard', to: '/log-security' },
      featured: true,
    },
    {
      icon: 'report',
      name: 'Report',
      tag: 'Evidence',
      description: 'Stored results you can read and compare.',
      title: 'Report',
      items: [
        'Reports stored as JSON and rendered as Markdown',
        'Severity breakdown and one risk score per report',
        'Stage criticality added to security priority',
        'Recommendations ordered by what to fix first',
      ],
      cta: { label: 'Browse reports', to: '/reports' },
    },
  ],
}

export const evidence = {
  eyebrow: 'Evidence, not guesses',
  title: 'Built so that every claim can be checked.',
  lead:
    'A finding without evidence is noise. GitShield keeps the file, the line, the detector and the confidence score attached to every result.',
  cards: [
    {
      tag: 'Verification',
      title: 'Verified before reported',
      body:
        'Each finding is checked against the code around it and marked likely, uncertain or rejected. A rejected item does not reach the report.',
    },
    {
      tag: 'Prioritization',
      title: 'Ranked by blast radius',
      body:
        'Severity and confidence meet pipeline stage criticality, so a missing audit event outranks a naming warning.',
    },
    {
      tag: 'Durability',
      title: 'Receipts that outlive the run',
      body:
        'A report keeps its findings, summary and recommendations. Compare two runs without re-scanning anything.',
    },
  ],
}

export const faq = {
  eyebrow: 'FAQ',
  title: 'Everything you need to know, answered.',
  items: [
    {
      q: 'What does GitShield read from my repository?',
      a: 'The default branch and the source files it needs for the analysis. GitShield has no write access: it does not push, comment or open pull requests.',
    },
    {
      q: 'Do I need a GitHub token?',
      a: 'Public repositories work without one. Private repositories need a token configured on the backend. Credentials stay there and are never sent to the browser.',
    },
    {
      q: 'Does the analysis require AI?',
      a: 'No. Deterministic scanners run first and produce the findings. AI review is optional, and the provider is a backend setting.',
    },
    {
      q: 'What exactly is LogGuard?',
      a: 'A log-intelligence view of your pipeline. It compares the events each stage should have produced with the events that arrived, then records a discrepancy or an incident when the gap is real.',
    },
    {
      q: 'How is a finding prioritised?',
      a: 'Severity and confidence rank the finding. For log work, stage criticality is added on top, so a gap on a protected stage ranks above a cosmetic problem.',
    },
    {
      q: 'Can I export a report?',
      a: 'Reports are stored as JSON and rendered as Markdown in the dashboard. There is no download button in the interface yet.',
    },
  ],
}

export const cta = {
  title: 'Start with one repository.',
  body:
    'Run a first analysis, read the report, then decide which layer to fix first. No install on your repositories, and no write access.',
  primary: { label: 'Start scanning', to: '/analysis/new' },
  secondary: { label: 'Open dashboard', to: '/dashboard' },
}

export const footer = {
  blurb:
    'GitShield reads repository data and log telemetry. All credentials stay on the backend and are never sent to the browser.',
  columns: [
    {
      title: 'Product',
      links: [
        { label: 'Security analysis', href: '#security' },
        { label: 'LogGuard', href: '#logguard' },
        { label: 'Coverage', href: '#coverage' },
        { label: 'Workflow', href: '#how-it-works' },
      ],
    },
    {
      title: 'App',
      links: [
        { label: 'Overview', to: '/dashboard' },
        { label: 'Analyze a repository', to: '/analysis/new' },
        { label: 'Findings', to: '/findings' },
        { label: 'Reports', to: '/reports' },
      ],
    },
    {
      title: 'Operations',
      links: [
        { label: 'Log security', to: '/log-security' },
        { label: 'Settings', to: '/settings' },
        { label: 'FAQ', href: '#faq' },
      ],
    },
  ],
  fineprint: 'Read-only analysis. GitShield never modifies the repositories it reviews.',
}
