/** App URLs with ids in the query string: the static export has no server to resolve dynamic paths. */

const q = (params: Record<string, string>) => new URLSearchParams(params).toString()

export const routes = {
  answer: (answerId: string) => `/hr/answers?${q({ id: answerId })}`,
  candidateResult: (candidateId: string, roleId: string) => `/hr/candidates/result?${q({ id: candidateId, role: roleId })}`,
  question: (roleId: string, index: number) => `/interview/question?${q({ role: roleId, index: String(index) })}`,
  interviewResult: (roleId: string) => `/interview/result?${q({ role: roleId })}`,
}
