import type {
  AuditEntry,
  Citation,
  Claim,
  ConversationDetail,
  Deal,
  DealListItem,
  FirmSettings,
  Me,
  Memo,
  RunSummary,
  Source,
  Template,
  Thesis,
  Usage,
  User,
} from '@/api/types'

/** Invented test data. */
export const IDS = {
  firm: 'f0000000-0000-4000-8000-000000000001',
  user: 'u0000000-0000-4000-8000-000000000001',
  deal: 'd0000000-0000-4000-8000-000000000001',
  deal2: 'd0000000-0000-4000-8000-000000000002',
  run: 'r0000000-0000-4000-8000-000000000001',
  memo: 'm0000000-0000-4000-8000-000000000001',
  claim: 'c0000000-0000-4000-8000-000000000001',
  claim2: 'c0000000-0000-4000-8000-000000000002',
  source: 's0000000-0000-4000-8000-000000000001',
  source2: 's0000000-0000-4000-8000-000000000002',
  document: 'o0000000-0000-4000-8000-000000000001',
  conversation: 'v0000000-0000-4000-8000-000000000001',
} as const

const CREATED = '2026-11-20T10:00:00Z'

export function user(overrides: Partial<User> = {}): User {
  return { id: IDS.user, email: 'avery@example.test', name: 'Avery Lin', role: 'analyst', is_active: true, ...overrides }
}

export function me(role = 'analyst'): Me {
  return { user: user({ role }), firm_id: IDS.firm, firm_name: 'Juniper Ventures' }
}

export function dealListItem(overrides: Partial<DealListItem> = {}): DealListItem {
  return {
    id: IDS.deal,
    name: 'Acme Robotics',
    domain: 'acme.example',
    stage: 'screening',
    fit_label: 'prioritize',
    summary: 'Warehouse picking robots.',
    origin: 'upload',
    flags: [],
    created_at: CREATED,
    triage_status: 'succeeded',
    deep_status: null,
    ...overrides,
  }
}

export function run(overrides: Partial<RunSummary> = {}): RunSummary {
  return {
    id: IDS.run,
    tier: 'triage',
    status: 'succeeded',
    step: null,
    error: null,
    created_at: CREATED,
    finished_at: CREATED,
    cost_usd: '0.0420',
    eta_minutes: null,
    ...overrides,
  }
}

export function deal(overrides: Partial<Deal> = {}): Deal {
  return {
    ...dealListItem(),
    fit_reasons: [],
    crm_record_id: null,
    crm_status: null,
    documents: [
      {
        id: IDS.document,
        kind: 'deck',
        filename: 'acme-deck.pdf',
        status: 'parsed',
        error: null,
        page_count: 14,
        hidden_text_chars: 0,
        source_id: IDS.source,
        created_at: CREATED,
      },
    ],
    runs: [run()],
    ...overrides,
  }
}

export function citation(overrides: Partial<Citation> = {}): Citation {
  return {
    source_id: IDS.source,
    source_title: 'Acme pitch deck',
    source_kind: 'deck',
    source_url: null,
    founder_material: true,
    trust_rank: 3,
    retrieved_at: CREATED,
    stance: 'supports',
    quote: 'ARR of $2.1M',
    page: 4,
    char_start: 11,
    char_end: 23,
    ...overrides,
  }
}

export function claim(overrides: Partial<Claim> = {}): Claim {
  return {
    id: IDS.claim,
    section_key: 'snapshot',
    text: 'Acme has $2.1M in annual recurring revenue.',
    normalized_value: '$2,100,000 ARR',
    claim_type: 'traction',
    status: 'founder_reported',
    high_stakes: false,
    reviewer_verdict: null,
    citations: [citation()],
    my_feedback: null,
    ...overrides,
  }
}

export function triageMemo(overrides: Partial<Memo> = {}): Memo {
  return {
    id: IDS.memo,
    run_id: IDS.run,
    kind: 'triage',
    fit_label: 'prioritize',
    thesis_version: 3,
    template_version: null,
    sections: [
      {
        key: 'snapshot',
        title: 'Key facts',
        summary: 'Warehouse picking robots.',
        company: { name: 'Acme Robotics', website: 'https://acme.example', one_liner: 'Warehouse picking robots.', stage: 'seed', sector: 'Robotics', geography: 'Europe', round_size_usd: 3000000 },
        red_flags: ['Revenue figure differs between slides 4 and 12.'],
      },
    ],
    fit_reasons: [
      {
        criterion: 'Stage',
        assessment: 'meets',
        explanation: 'Raising a seed round.',
        citations: [{ source_id: IDS.source, stance: 'supports', quote: 'Seed round', char_start: 48, char_end: 58, page: 2, repaired: false }],
      },
    ],
    founder_questions: [],
    dropped_claims: 0,
    claims: [claim()],
    created_at: CREATED,
    ...overrides,
  }
}

export function deepMemo(overrides: Partial<Memo> = {}): Memo {
  return {
    ...triageMemo(),
    kind: 'deep',
    template_version: 2,
    sections: [
      { key: 'overview', title: 'Company overview', summary: 'Acme sells picking robots to warehouses.' },
      { key: 'traction', title: 'Traction and financials', summary: 'Revenue is reported by the company.' },
    ],
    fit_reasons: [{ criterion: 'overall', assessment: 'unclear', explanation: 'Strong team; revenue needs checking.', citations: [] }],
    founder_questions: [
      { question: 'What is your net revenue retention?', about: 'retention', origin: 'model' },
      { question: 'Sources disagree on ARR. Which is right?', about: 'conflicting sources', origin: 'conflict' },
    ],
    dropped_claims: 2,
    claims: [
      claim({ id: IDS.claim, section_key: 'overview', text: 'Acme was founded in 2021.', status: 'corroborated', reviewer_verdict: 'supported' }),
      claim({
        id: IDS.claim2,
        section_key: 'traction',
        text: 'Acme has $2.1M ARR.',
        status: 'conflicting',
        citations: [citation(), citation({ source_id: IDS.source2, source_title: 'Trade press article', source_kind: 'web', founder_material: false, stance: 'contradicts', quote: 'about $1M in revenue' })],
      }),
    ],
    ...overrides,
  }
}

export function source(overrides: Partial<Source> = {}): Source {
  return {
    id: IDS.source,
    kind: 'deck',
    title: 'Acme pitch deck',
    url: null,
    publisher: null,
    trust_rank: 3,
    founder_material: true,
    license_scope: 'internal',
    text: 'Slide one. ARR of $2.1M and growing. Slide two. Seed round of $3M.',
    page_starts: [0, 37],
    retrieved_at: CREATED,
    ...overrides,
  }
}

export function conversation(overrides: Partial<ConversationDetail> = {}): ConversationDetail {
  return { id: IDS.conversation, deal_id: IDS.deal, title: 'What is the ARR?', created_at: CREATED, messages: [], ...overrides }
}

export function settings(overrides: Partial<FirmSettings> = {}): FirmSettings {
  return {
    name: 'Juniper Ventures',
    intake_address: 'deals+abc123@in.example.test',
    monthly_budget_usd: '500.00',
    auto_deep_on_prioritize: false,
    retention_days: 365,
    crm_kind: null,
    crm_url: null,
    crm_secret_set: false,
    ...overrides,
  }
}

export function thesis(overrides: Partial<Thesis> = {}): Thesis {
  return {
    version: 3,
    status: 'active',
    created_at: CREATED,
    criteria: {
      summary: 'Seed and Series A business software.',
      stages: ['seed', 'series_a'],
      sectors: ['B2B software', 'Developer tools'],
      geographies: ['Europe'],
      check_size: { min_usd: 500000, max_usd: 4000000 },
      must_haves: ['Technical founder'],
      deal_breakers: [],
    },
    ...overrides,
  }
}

export function template(overrides: Partial<Template> = {}): Template {
  return {
    version: 2,
    status: 'active',
    created_at: CREATED,
    sections: [
      { key: 'overview', title: 'Company overview', guidance: 'What the company does.' },
      { key: 'team', title: 'Team', guidance: 'Founders and key hires.' },
    ],
    ...overrides,
  }
}

export function usage(overrides: Partial<Usage> = {}): Usage {
  return {
    month_spend_usd: '120.50',
    monthly_budget_usd: '500.00',
    runs_by_tier: { triage: 40, deep: 3 },
    average_cost_by_tier: { triage: '0.0500', deep: '6.2000' },
    citation_failure_rate: 0.042,
    feedback_counts: { correct: 12, incorrect: 2 },
    ...overrides,
  }
}

export function auditEntry(id: number, overrides: Partial<AuditEntry> = {}): AuditEntry {
  return { id, actor_id: IDS.user, action: 'deal.updated', entity_type: 'deal', entity_id: IDS.deal, detail: { stage: 'diligence' }, created_at: CREATED, ...overrides }
}
