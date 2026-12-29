export const meta = {
  name: 'review-gate',
  description: 'The goal loop review gate: code review, simplification and security together, then QA',
  whenToUse: 'A phase of a repository set up by new-goal-loop is implemented and committed. Optional: the manual lanes do the same.',
  phases: [{ title: 'Review' }, { title: 'QA' }],
}

// Lanes and verdict words are those of the work-order templates in the
// new-goal-loop skill. A lane passes on one of its `passes` words.
const LANES = [
  { lane: 'code-review', phase: 'Review', verdicts: ['APPROVE', 'REQUEST CHANGES'], passes: ['APPROVE'] },
  {
    lane: 'simplify',
    phase: 'Review',
    verdicts: ['APPLY-RECOMMENDED', 'OPTIONAL', 'DO-NOT-APPLY'],
    passes: ['APPLY-RECOMMENDED', 'OPTIONAL', 'DO-NOT-APPLY'],
    // Advice: the lead decides what to apply, and none of it blocks.
    advice: true,
  },
  { lane: 'security', phase: 'Review', verdicts: ['PASS', 'BLOCK'], passes: ['PASS'] },
  { lane: 'qa', phase: 'QA', verdicts: ['PASS', 'NEEDS WORK'], passes: ['PASS'] },
]

// `args` may arrive as JSON text when it is typed after the command.
const input = (typeof args === 'string' ? JSON.parse(args) : args) || {}
const missing = [
  // Not `!input[key]`: Phase 0 may arrive as the number 0.
  ...['repo', 'phase', 'base', 'head', 'model'].filter(key => (input[key] ?? '') === ''),
  ...LANES.filter(({ lane }) => !(input.workOrders || {})[lane]).map(({ lane }) => `workOrders.${lane}`),
]
if ((input.phase ?? '') !== '' && !/^(?!\.{1,2}$)[\w.-]+$/.test(input.phase)) missing.push('phase as one folder name')
if (missing.length) throw new Error(`review-gate needs: ${missing.join(', ')}`)

const reportPath = lane => `docs/phases/${input.phase}/reports/${lane}.md`

const schema = ({ verdicts, advice }) => ({
  type: 'object',
  required: ['verdict', 'blocking', 'report'],
  properties: {
    verdict: { type: 'string', enum: verdicts },
    blocking: {
      type: 'array',
      items: { type: 'string' },
      description: advice
        ? 'One line for each APPLY-RECOMMENDED item'
        : 'The BLOCKING findings, each with file:line. Empty if there are none',
    },
    report: { type: 'string', description: 'The path of the report file you wrote' },
  },
})

const prompt = lane => `You are the ${lane} lane of the review gate for phase ${input.phase}.
Repository: ${input.repo}
Diff under review: git diff ${input.base}...${input.head}

Read your work order, ${input.workOrders[lane]} (relative to the repository), and follow the part under its --- line. Where it names a branch or main...<branch>, use the diff above. If another placeholder in it is still unfilled, take the value from GOAL.md and CLAUDE.md, and say in your report what you could not fill.

Write your full report to ${reportPath(lane)} in that repository. It is the only full copy, so write it before you answer. Do not commit it. Then return your verdict, the blocking findings and that path.`

const review = spec => () =>
  agent(prompt(spec.lane), {
    label: spec.lane,
    phase: spec.phase,
    model: input.model,
    agentType: 'general-purpose',
    schema: schema(spec),
  })

phase('Review')
const results = await parallel(LANES.filter(spec => spec.phase === 'Review').map(review))
// QA runs the gate command, and two runs in one tree collide, so it goes alone.
phase('QA')
results.push(...(await parallel(LANES.filter(spec => spec.phase === 'QA').map(review))))

// A lane that returned nothing, or names no report where it belongs, has not
// passed. A script has no file access, so it cannot check that the file exists.
const lanes = LANES.map(({ lane, passes, advice }, i) => {
  const result = results[i]
  if (!result) return { lane, verdict: 'NO REPORT', passed: false, blocking: [], report: reportPath(lane) }
  const named = String(result.report).replaceAll('\\', '/')
  const inPlace = named === reportPath(lane) || named.endsWith(`/${reportPath(lane)}`)
  const passed = inPlace && passes.includes(result.verdict) && (advice || result.blocking.length === 0)
  return { lane, verdict: result.verdict, passed, blocking: result.blocking, report: result.report }
})
const notPassed = lanes.filter(entry => !entry.passed).map(entry => entry.lane)

return {
  verdict: notPassed.length ? 'NEEDS WORK' : 'PASS',
  notPassed,
  phase: input.phase,
  base: input.base,
  head: input.head,
  lanes,
}
