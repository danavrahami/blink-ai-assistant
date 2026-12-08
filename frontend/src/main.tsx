import { StrictMode, Suspense, lazy } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'

// Loaded only on /admin, so the chat never downloads the dashboard's code or its CSS.
const AdminPage = lazy(() => import('./admin/AdminPage.tsx'))

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {location.pathname.startsWith('/admin') ? <Suspense fallback={null}><AdminPage /></Suspense> : <App />}
  </StrictMode>,
)
