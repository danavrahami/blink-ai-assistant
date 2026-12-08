import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import AdminPage from './admin/AdminPage.tsx'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {location.pathname.startsWith('/admin') ? <AdminPage /> : <App />}
  </StrictMode>,
)
