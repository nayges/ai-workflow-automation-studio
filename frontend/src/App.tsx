import { Navigate, Route, Routes } from 'react-router-dom'
import { Layout } from './components/Layout'
import { Loading } from './components/ui'
import Approvals from './pages/Approvals'
import Audit from './pages/Audit'
import Builder from './pages/Builder'
import Dashboard from './pages/Dashboard'
import DeadLetters from './pages/DeadLetters'
import Discovery from './pages/Discovery'
import Login from './pages/Login'
import RunDetail from './pages/RunDetail'
import Runs from './pages/Runs'
import Templates from './pages/Templates'
import Workflows from './pages/Workflows'
import { useApp } from './state'

export default function App() {
  const { me, ready } = useApp()
  if (!ready) return <Loading />
  if (!me) return <Login />
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route path="/workflows" element={<Workflows />} />
        <Route path="/workflows/:id" element={<Builder />} />
        <Route path="/templates" element={<Templates />} />
        <Route path="/runs" element={<Runs />} />
        <Route path="/runs/:id" element={<RunDetail />} />
        <Route path="/approvals" element={<Approvals />} />
        <Route path="/dead-letters" element={<DeadLetters />} />
        <Route path="/discovery" element={<Discovery />} />
        <Route path="/audit" element={<Audit />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  )
}
