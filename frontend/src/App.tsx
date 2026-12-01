import { useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import { NavLink, Outlet } from 'react-router-dom'

import { api } from './libs/api'

const TABS = [
  { to: '/chat', label: 'Chat' },
  { to: '/documents', label: 'Documents' },
  { to: '/extracted', label: 'Extracted Data'}
]

export default function App() {
  const { data: health, isError } = useQuery({
    queryKey: ['health'],
    queryFn: api.health,
    refetchInterval: 30_000,
  })

  return (
    <div className="flex h-full flex-col">
      <header className="border-b border-ink-400 bg-white">
        <div className="mx-auto flex max-w-7xl items-center gap-6 px-6 py-3">
          <div className="flex items-center gap-2.5">
            <div className="grid size-8 place-items-center rounded-md bg-accent-600 text-sm font-bold text-white">
              ABN
            </div>
            <div className="leading-tight">
              <div className="text-sm font-semibold text-ink-900">ABN AMRO Annual Report Intelligence</div>
            </div>
          </div>

          <nav className="flex items-center gap-1">
            {TABS.map((tab) => (
              <NavLink
                key={tab.to}
                to={tab.to}
                className={({ isActive }) =>
                  clsx(
                    'rounded-md px-3 py-1.5 text-sm font-medium transition-colors',
                    isActive
                      ? 'bg-accent-50 text-accent-700'
                      : 'text-ink-600 hover:bg-ink-100 hover:text-ink-900',
                  )
                }
              >
                {tab.label}
              </NavLink>
            ))}
          </nav>

          <div className="ml-auto flex items-center gap-3 text-xs">
            <StatusDot ok={!isError && health?.status === 'ok'} />
            <span className="text-ink-500">
              {isError ? 'Backend unreachable' : health ? `v${health.version}` : 'Connecting…'}
            </span>
          </div>
          
        </div>
      </header>
      <main className="min-h-0 flex-1 overflow-hidden">
        <Outlet />
      </main>
    </div>
  )
}

function StatusDot({ ok }: { ok: boolean }) {
  return (
    <span
      className={clsx('size-2 rounded-full', ok ? 'bg-emerald-500' : 'bg-red-500')}
      aria-label={ok ? 'Backend healthy' : 'Backend unreachable'}
    />
  )
}
