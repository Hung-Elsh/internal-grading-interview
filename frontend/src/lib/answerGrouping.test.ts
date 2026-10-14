import { describe, expect, it } from 'vitest'

import type { TreeRole } from '../api/hr'
import { groupAnswers } from './answerGrouping'

const answer = (id: string, position: number, score: number | null = null) =>
  ({ answer_id: id, question_id: `Q${position}`, position, answer_type: 'text' as const, score,
     suggested_score: null, job_status: null })

const candidate = (id: string, name: string, answers: ReturnType<typeof answer>[]) => ({
  candidate_id: id, candidate_name: name, session_status: 'submitted' as const, question_count: 6,
  scored_count: answers.filter((a) => a.score !== null).length, answers,
})

const TREE: TreeRole[] = [
  { role_id: 'backend-engineer', role_name: 'Backend Engineer',
    candidates: [candidate('C2', 'Binh', [answer('A1', 1, 3)]), candidate('C1', 'An', [answer('A2', 1)])] },
  { role_id: 'sales-executive', role_name: 'Sales Executive',
    candidates: [candidate('C1', 'An', [answer('A3', 2), answer('A4', 3, 4)])] },
]

describe('groupAnswers', () => {
  it('by role keeps the API order: role, then candidate', () => {
    const groups = groupAnswers(TREE, 'role')

    expect(groups.map((g) => [g.title, g.meta])).toEqual([['Backend Engineer', '2 candidates'], ['Sales Executive', '1 candidate']])
    expect(groups[0].subgroups.map((s) => s.title)).toEqual(['Binh (C2)', 'An (C1)'])
    expect(groups[0].subgroups[0].meta).toBe('1/1 scored · 1/6 answered · submitted')
  })

  it('by candidate merges a candidate across roles, sorted by name', () => {
    const groups = groupAnswers(TREE, 'candidate')

    expect(groups.map((g) => [g.title, g.meta])).toEqual([['An (C1)', '2 roles'], ['Binh (C2)', '1 role']])
    expect(groups[0].subgroups.map((s) => [s.title, s.roleId, s.answers.length])).toEqual([
      ['Backend Engineer', 'backend-engineer', 1],
      ['Sales Executive', 'sales-executive', 2],
    ])
  })

  it('never loses or duplicates an answer', () => {
    for (const by of ['role', 'candidate'] as const) {
      const ids = groupAnswers(TREE, by).flatMap((g) => g.subgroups.flatMap((s) => s.answers.map((a) => a.answer_id)))
      expect(ids.sort()).toEqual(['A1', 'A2', 'A3', 'A4'])
    }
  })

  it('handles an empty tree', () => {
    expect(groupAnswers([], 'candidate')).toEqual([])
  })
})
