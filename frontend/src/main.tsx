import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import App from '@/App'
import 'highlight.js/styles/github.css'
import '@/index.css'

const rootElement = document.getElementById('root')
if (rootElement === null) {
  throw new Error('Root element #root is missing from index.html')
}

createRoot(rootElement).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
