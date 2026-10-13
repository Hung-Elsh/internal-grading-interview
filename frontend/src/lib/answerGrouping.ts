/** Turns the API's role -> candidate tree into the two-level groups the answers page renders. */

import type { TreeRole } from '../api/hr'

export type GroupBy = 'role' | 'candidate'

export type AnswerItem = TreeRole['candidates'][number]['answers'][number]

export type AnswerSubgroup = {
  key: string
  title: string
  meta: string
  candidateId: string
  roleId: string
  answers: AnswerItem[]
}

export type AnswerGroup = { key: string; title: string; meta: string; subgroups: AnswerSubgroup[] }

function progress(c: TreeRole['candidates'][number]): string {
  return `${c.scored_count}/${c.answers.length} scored · ${c.answers.length}/${c.question_count} answered · ${c.session_status.replace('_', ' ')}`
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`

export function groupAnswers(tree: TreeRole[], by: GroupBy): AnswerGroup[] {
  return by === 'role' ? byRole(tree) : byCandidate(tree)
}

function byRole(tree: TreeRole[]): AnswerGroup[] {
  return tree.map((role) => ({
    key: role.role_id,
    title: role.role_name,
    meta: plural(role.candidates.length, 'candidate'),
    subgroups: role.candidates.map((c) => ({
      key: `${role.role_id}:${c.candidate_id}`,
      title: `${c.candidate_name} (${c.candidate_id})`,
      meta: progress(c),
      candidateId: c.candidate_id,
      roleId: role.role_id,
      answers: c.answers,
    })),
  }))
}

function byCandidate(tree: TreeRole[]): AnswerGroup[] {
  const groups = new Map<string, AnswerGroup>()
  for (const role of tree) {
    for (const c of role.candidates) {
      const group = groups.get(c.candidate_id) ??
        { key: c.candidate_id, title: `${c.candidate_name} (${c.candidate_id})`, meta: '', subgroups: [] }
      group.subgroups.push({
        key: `${c.candidate_id}:${role.role_id}`,
        title: role.role_name,
        meta: progress(c),
        candidateId: c.candidate_id,
        roleId: role.role_id,
        answers: c.answers,
      })
      groups.set(c.candidate_id, group)
    }
  }
  return [...groups.values()]
    .map((g) => ({ ...g, meta: plural(g.subgroups.length, 'role') }))
    .sort((a, b) => a.title.localeCompare(b.title))
}
