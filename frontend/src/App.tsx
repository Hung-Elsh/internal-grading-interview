import { Navigate, Route, Routes } from 'react-router-dom'

import { HrShell } from './components/HrLayout'
import { AnswerReview } from './pages/hr/AnswerReview'
import { AnswerTree } from './pages/hr/AnswerTree'
import { CandidateResult } from './pages/hr/CandidateResult'
import { Candidates } from './pages/hr/Candidates'
import { HrLogin } from './pages/hr/HrLogin'
import { Jobs } from './pages/hr/Jobs'
import { InterviewEntry } from './pages/InterviewEntry'
import { QuestionRoute } from './pages/QuestionPage'
import { ResultPage } from './pages/ResultPage'

function App() {
  return (
    <Routes>
      <Route path="/interview" element={<InterviewEntry />} />
      <Route path="/interview/question" element={<QuestionRoute />} />
      <Route path="/interview/result" element={<ResultPage />} />
      <Route path="/hr/login" element={<HrLogin />} />
      <Route path="/hr" element={<HrShell />}>
        <Route index element={<AnswerTree />} />
        <Route path="answers/:answerId" element={<AnswerReview />} />
        <Route path="candidates" element={<Candidates />} />
        <Route path="candidates/:candidateId/result" element={<CandidateResult />} />
        <Route path="jobs" element={<Jobs />} />
      </Route>
      <Route path="*" element={<Navigate to="/interview" replace />} />
    </Routes>
  )
}

export default App
