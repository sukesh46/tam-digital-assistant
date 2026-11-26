import { Navigate, Route, Routes } from 'react-router-dom'
import { AppShell } from './components/AppShell'
import { LiveRunPage } from './pages/LiveRun'
import { NewReviewPage } from './pages/NewReview'
import { ResultsPage } from './pages/Results'

export default function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<NewReviewPage />} />
        <Route path="run" element={<LiveRunPage />} />
        <Route path="run/:jobId" element={<LiveRunPage />} />
        <Route path="results" element={<ResultsPage />} />
        <Route path="results/:jobId" element={<ResultsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}
