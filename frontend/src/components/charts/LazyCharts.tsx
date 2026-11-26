import { Suspense, lazy } from 'react';
import { Skeleton } from '../ui/Skeleton';

const WeeklyBarsLazy = lazy(() => import('./Charts').then((m) => ({ default: m.WeeklyBars })));
const NetworkLinesLazy = lazy(() => import('./Charts').then((m) => ({ default: m.NetworkLines })));

const fallback = <Skeleton className="h-64 w-full" />;

/** Recharts se carga bajo demanda (code splitting): no pesa en la primera carga. */
export function WeeklyBars(props: { data: { dia: string; publicadas: number }[] }) {
  return (
    <Suspense fallback={fallback}>
      <WeeklyBarsLazy {...props} />
    </Suspense>
  );
}

export function NetworkLines(props: { data: Record<string, string | number | undefined>[] }) {
  return (
    <Suspense fallback={fallback}>
      <NetworkLinesLazy {...props} />
    </Suspense>
  );
}
