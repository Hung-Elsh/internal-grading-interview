import { Navigate, Route, Routes } from 'react-router-dom'

import { InterviewEntry } from './pages/InterviewEntry'
import { QuestionRoute } from './pages/QuestionPage'
import { ResultPage } from './pages/ResultPage'

function App() {
  return (
    <Routes>
      <Route path="/interview" element={<InterviewEntry />} />
      <Route path="/interview/question" element={<QuestionRoute />} />
      <Route path="/interview/result" element={<ResultPage />} />
      <Route path="*" element={<Navigate to="/interview" replace />} />
    </Routes>
  )
}

export default App
