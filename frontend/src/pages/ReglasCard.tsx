import { useEffect, useState } from 'react';
import { api } from '../api/client';
import { useResource } from '../api/hooks';
import { userMessage } from '../api/client';
import { useQueryClient } from '@tanstack/react-query';
import { useCodeGate } from '../components/ui/CodeGate';
import { useToast } from '../components/ui/Toast';
import { Button } from '../components/ui/Button';
import { FormField, TextInput } from '../components/ui/FormField';
import { Card, ResourceView } from '../components/ui/PageParts';

interface Limites {
  max_contenidos_dia: number;
  max_por_red_dia: number;
  max_atrasados_al_arrancar: number;
}
interface SettingsMap {
  settings: { limites?: Partial<Limites> } & Record<string, unknown>;
}

const DEFAULTS: Limites = { max_contenidos_dia: 4, max_por_red_dia: 3, max_atrasados_al_arrancar: 1 };
/** Límites duros del programa (F2-02): la configuración solo puede bajarlos. */
const HARD: Limites = { max_contenidos_dia: 4, max_por_red_dia: 3, max_atrasados_al_arrancar: 1 };
const ROWS: { key: keyof Limites; label: string; hint: string }[] = [
  { key: 'max_contenidos_dia', label: 'Máximo de publicaciones por día', hint: 'Entre 0 y 4 en total, sumando todas las redes.' },
  { key: 'max_por_red_dia', label: 'Máximo por red cada día', hint: 'Entre 0 y 3 en cada red.' },
  { key: 'max_atrasados_al_arrancar', label: 'Publicaciones atrasadas que se recuperan al encender', hint: '0 o 1. Evita que se acumulen publicaciones si el computador estuvo apagado.' },
];

function Form({ initial }: { initial: Limites }) {
  const [v, setV] = useState<Record<keyof Limites, string>>(() => toText(initial));
  const [err, setErr] = useState<string>();
  useEffect(() => setV(toText(initial)), [initial]);
  const toast = useToast();
  const qc = useQueryClient();
  const gate = useCodeGate();
  const [saving, setSaving] = useState(false);
  // Cambiar límites es una acción crítica (F7-04): si el programa pide código, se abre el diálogo.
  const save = async (valor: Limites) => {
    setSaving(true);
    await gate.attempt('cambiar_limites', (codigo) => api.put('/api/settings/limites', { valor, ...(codigo ? { codigo } : {}) }), {
      confirmLabel: 'Guardar reglas',
      onSuccess: () => {
        toast.push({ tone: 'exito', title: 'Reglas guardadas', message: 'Los nuevos límites se aplican desde la próxima publicación.' });
        void qc.invalidateQueries({ queryKey: ['settings-all'] });
      },
      onError: (err) => toast.push({ tone: 'error', title: 'No se pudieron guardar las reglas', message: userMessage(err) }),
    });
    setSaving(false);
  };
  const dirty = JSON.stringify(v) !== JSON.stringify(toText(initial));
  return (
    <form
      noValidate
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        const out = {} as Limites;
        for (const r of ROWS) {
          const raw = v[r.key].trim();
          if (!/^\d+$/.test(raw)) return setErr(`«${r.label}» debe ser un número entero.`);
          const n = Number(raw);
          if (n > HARD[r.key]) return setErr(`«${r.label}» no puede pasar de ${HARD[r.key]}: es un límite de seguridad del programa.`);
          out[r.key] = n;
        }
        setErr(undefined);
        void save(out);
      }}
    >
      {ROWS.map((r) => (
        <FormField key={r.key} label={r.label} hint={r.hint}>
          {(p) => <TextInput {...p} inputMode="numeric" className="num max-w-[8rem]" value={v[r.key]} onChange={(e) => setV((c) => ({ ...c, [r.key]: e.target.value }))} />}
        </FormField>
      ))}
      {err ? (
        <p role="alert" className="text-small font-semibold text-sem-error-fg">
          {err}
        </p>
      ) : null}
      <Button type="submit" disabled={!dirty} loading={saving} loadingLabel="Guardando...">
        Guardar reglas
      </Button>
      {gate.dialog}
    </form>
  );
}

function toText(l: Limites): Record<keyof Limites, string> {
  return {
    max_contenidos_dia: String(l.max_contenidos_dia),
    max_por_red_dia: String(l.max_por_red_dia),
    max_atrasados_al_arrancar: String(l.max_atrasados_al_arrancar),
  };
}

/** Reglas de publicación: límites diarios (solo se pueden bajar). */
export function ReglasCard() {
  const q = useResource<SettingsMap>('settings-all', '/api/settings');
  return (
    <Card title="Reglas de publicación" className="mt-8">
      <p className="mb-4 max-w-prose text-base text-ink-2">
        Topes que el programa respeta siempre, aunque la IA proponga más. Pueden bajarse, pero no superar los límites de seguridad.
      </p>
      <ResourceView
        query={q}
        endpoint="/api/settings"
        fallback="cards"
        notConnected={{ title: 'Las reglas aún no están conectadas', description: 'Falta conectar los ajustes con el programa.' }}
        empty={{ title: 'Sin reglas', description: 'No se pudieron leer los ajustes.' }}
      >
        {(d) => <Form initial={{ ...DEFAULTS, ...(d.settings.limites ?? {}) }} />}
      </ResourceView>
    </Card>
  );
}
