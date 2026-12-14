import { Fragment } from 'react';
import type { ReactNode } from 'react';

/**
 * Renderizador mínimo de Markdown para textos propios (política de privacidad): títulos, párrafos,
 * listas, citas, tablas y negrita/cursiva/código. Todo se construye con nodos de React (nunca con
 * HTML crudo), así que un texto con etiquetas se muestra como texto y no se ejecuta.
 */
function inline(text: string, keyBase: string): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|`[^`]+`)/g;
  let last = 0;
  let i = 0;
  for (const m of text.matchAll(re)) {
    const idx = m.index ?? 0;
    if (idx > last) out.push(text.slice(last, idx));
    const tok = m[0];
    const key = `${keyBase}-${i++}`;
    if (tok.startsWith('**')) out.push(<strong key={key}>{tok.slice(2, -2)}</strong>);
    else if (tok.startsWith('`')) out.push(<code key={key} className="font-mono text-[0.875rem]">{tok.slice(1, -1)}</code>);
    else out.push(<em key={key}>{tok.slice(1, -1)}</em>);
    last = idx + tok.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

const cells = (line: string) =>
  line
    .trim()
    .replace(/^\||\|$/g, '')
    .split('|')
    .map((c) => c.trim());

export function MarkdownLite({ source }: { source: string }) {
  const lines = source.replace(/\r\n/g, '\n').split('\n');
  const blocks: ReactNode[] = [];
  let i = 0;
  let n = 0;
  while (i < lines.length) {
    const line = lines[i] ?? '';
    const key = `b${n++}`;
    if (line.trim() === '') {
      i++;
    } else if (/^#{1,4}\s/.test(line)) {
      const level = (/^#+/.exec(line)?.[0].length ?? 1) as 1 | 2 | 3 | 4;
      const text = line.replace(/^#+\s*/, '');
      if (level === 1) blocks.push(<h2 key={key} className="font-display text-h2 font-semibold text-ink">{inline(text, key)}</h2>);
      else if (level === 2) blocks.push(<h3 key={key} className="mt-6 text-h3 font-semibold text-ink">{inline(text, key)}</h3>);
      else blocks.push(<h4 key={key} className="mt-4 text-base font-semibold text-ink">{inline(text, key)}</h4>);
      i++;
    } else if (/^---+$/.test(line.trim())) {
      blocks.push(<hr key={key} className="stitch-line my-4 border-0" />);
      i++;
    } else if (line.startsWith('>')) {
      const parts: string[] = [];
      while (i < lines.length && (lines[i] ?? '').startsWith('>')) {
        parts.push((lines[i] ?? '').replace(/^>\s?/, ''));
        i++;
      }
      blocks.push(
        <blockquote key={key} className="rounded-md border border-[color-mix(in_srgb,var(--sem-aviso-fg)_25%,transparent)] bg-sem-aviso-bg px-4 py-3 text-small text-sem-aviso-fg">
          {parts.map((p, k) => (
            <p key={k}>{inline(p, `${key}-${k}`)}</p>
          ))}
        </blockquote>,
      );
    } else if (line.trim().startsWith('|')) {
      const rows: string[][] = [];
      while (i < lines.length && (lines[i] ?? '').trim().startsWith('|')) {
        const l = lines[i] ?? '';
        if (!/^\|?\s*:?-{2,}/.test(l.trim().replace(/^\|\s*/, '|'))) rows.push(cells(l));
        i++;
      }
      const [head, ...body] = rows;
      blocks.push(
        <div key={key} className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tabla (se desplaza hacia los lados)">
          <table className="w-full border-collapse text-left text-table">
            <thead>
              <tr>
                {(head ?? []).map((c, k) => (
                  <th key={k} scope="col" className="border-b-2 border-line-strong px-3 py-2 font-semibold text-ink">
                    {inline(c, `${key}-h${k}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {body.map((r, ri) => (
                <tr key={ri} className="border-b border-line align-top">
                  {r.map((c, k) => (
                    <td key={k} className="px-3 py-2 text-ink-2">
                      {inline(c, `${key}-${ri}-${k}`)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
    } else if (/^\s*(-|\d+\.)\s/.test(line)) {
      const ordered = /^\s*\d+\./.test(line);
      const items: string[] = [];
      while (i < lines.length && /^\s*(-|\d+\.)\s/.test(lines[i] ?? '')) {
        items.push((lines[i] ?? '').replace(/^\s*(-|\d+\.)\s+/, ''));
        i++;
      }
      const Tag = ordered ? 'ol' : 'ul';
      blocks.push(
        <Tag key={key} className={`space-y-1 pl-6 text-base text-ink-2 ${ordered ? 'list-decimal' : 'list-disc'}`}>
          {items.map((t, k) => (
            <li key={k}>{inline(t, `${key}-${k}`)}</li>
          ))}
        </Tag>,
      );
    } else {
      const parts: string[] = [];
      while (
        i < lines.length &&
        (lines[i] ?? '').trim() !== '' &&
        !/^(#{1,4}\s|>|\||\s*(-|\d+\.)\s|---)/.test(lines[i] ?? '')
      ) {
        parts.push((lines[i] ?? '').trim());
        i++;
      }
      if (parts.length === 0) {
        i++;
        continue;
      }
      blocks.push(
        <p key={key} className="max-w-prose text-base text-ink-2">
          {inline(parts.join(' '), key)}
        </p>,
      );
    }
  }
  return (
    <div className="space-y-3 [overflow-wrap:anywhere]">
      {blocks.map((b, k) => (
        <Fragment key={k}>{b}</Fragment>
      ))}
    </div>
  );
}
