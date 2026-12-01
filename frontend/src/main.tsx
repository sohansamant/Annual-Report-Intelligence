import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, Navigate, RouterProvider } from 'react-router-dom'

import App from './App'
import './index.css'
import Chat from './routes/Chat'
import Documents from './routes/Documents'
import Extractions from './routes/Extractions'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60_000,
      refetchOnWindowFocus: false,
      retry: 1,
    }
  }
})

const router = createBrowserRouter([
  {
    path: '/',
    element: <App/>,
    children:[
      { index: true, element: <Navigate to ="/chat" replace /> },
      { path: 'chat', element: <Chat />},
      { path: 'extracted', element: <Extractions /> },
      { path: 'documents', element: <Documents /> }
    ],
    errorElement: ( 
      <div className="p-8 text-red-500">
        <h1 className="text-2xl font-bold">Oops! Something went wrong.</h1>
      </div>
    )
  },
  {
    path: '*',
    element: <Navigate to="/" replace />
  }
])

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
)