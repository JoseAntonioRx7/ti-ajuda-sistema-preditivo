import {
  useEffect,
  useId,
  useRef,
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
} from "react";

import { IconClose, IconCritical, IconInfo, IconWarning } from "./icons";
import { date } from "../lib/format";
import s from "./ui.module.css";

function cx(...names: (string | false | null | undefined)[]): string {
  return names.filter(Boolean).join(" ");
}

// --- Botão --------------------------------------------------------------------------------

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "md" | "small";
  busy?: boolean;
};

export function Button({
  variant = "secondary",
  size = "md",
  busy = false,
  className,
  children,
  disabled,
  type = "button",
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      className={cx(s.button, s[variant], size === "small" && s.small, className)}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      {...props}
    >
      {children}
    </button>
  );
}

// --- Campos -------------------------------------------------------------------------------

type FieldShell = { label: string; hint?: ReactNode; error?: string | undefined };

function FieldShell({
  id,
  label,
  hint,
  error,
  children,
}: FieldShell & { id: string; children: ReactNode }) {
  return (
    <div className={s.field}>
      <label className={s.label} htmlFor={id}>
        {label}
      </label>
      {children}
      {error ? (
        <span className={s.error} id={`${id}-error`} role="alert">
          {error}
        </span>
      ) : hint ? (
        <span className={s.hint} id={`${id}-hint`}>
          {hint}
        </span>
      ) : null}
    </div>
  );
}

export function TextField({
  label,
  hint,
  error,
  ...props
}: FieldShell & InputHTMLAttributes<HTMLInputElement>) {
  const id = useId();
  return (
    <FieldShell id={id} label={label} hint={hint} error={error}>
      <input
        id={id}
        className={s.control}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : hint ? `${id}-hint` : undefined}
        {...props}
      />
    </FieldShell>
  );
}

export function SelectField({
  label,
  hint,
  error,
  children,
  ...props
}: FieldShell & SelectHTMLAttributes<HTMLSelectElement>) {
  const id = useId();
  return (
    <FieldShell id={id} label={label} hint={hint} error={error}>
      <select
        id={id}
        className={s.control}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : hint ? `${id}-hint` : undefined}
        {...props}
      >
        {children}
      </select>
    </FieldShell>
  );
}

// --- Estrutura ----------------------------------------------------------------------------

export function Card({ className, children, ...props }: React.HTMLAttributes<HTMLElement>) {
  return (
    <section className={cx(s.card, className)} {...props}>
      {children}
    </section>
  );
}

export type Tone = "critical" | "warning" | "good" | "info" | "neutral";

export function Badge({ tone, icon = true, children }: { tone: Tone; icon?: boolean; children: ReactNode }) {
  return (
    <span className={cx(s.badge, s[`badge-${tone}`])}>
      {icon && tone === "critical" && <IconCritical size={13} />}
      {icon && tone === "warning" && <IconWarning size={13} />}
      {icon && tone === "info" && <IconInfo size={13} />}
      {children}
    </span>
  );
}

export function Notice({ tone, children }: { tone: Exclude<Tone, "neutral" | "good">; children: ReactNode }) {
  const Icon = tone === "critical" ? IconCritical : tone === "warning" ? IconWarning : IconInfo;
  return (
    <div className={cx(s.notice, s[`badge-${tone}`])} role={tone === "critical" ? "alert" : "status"}>
      <Icon size={16} />
      <div>{children}</div>
    </div>
  );
}

export function Segmented<T extends string | number>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: { value: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
}) {
  return (
    <div className={s.segmented} role="group" aria-label={label}>
      {options.map((option) => (
        <button
          key={String(option.value)}
          type="button"
          className={s.segment}
          aria-pressed={option.value === value}
          onClick={() => onChange(option.value)}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

export function Skeleton({ height = 16, width = "100%" }: { height?: number; width?: number | string }) {
  return <div className={s.skeleton} style={{ height, width }} aria-hidden="true" />;
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className={s.empty}>
      <strong>{title}</strong>
      {children}
    </div>
  );
}

// --- Diálogo (elemento <dialog> nativo: foco preso e Esc de graça) ------------------------

export function Dialog({
  open,
  title,
  onClose,
  children,
  footer,
}: {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal?.();
    if (!open && dialog.open) dialog.close?.();
  }, [open]);

  return (
    <dialog
      ref={ref}
      className={s.dialog}
      aria-labelledby={titleId}
      onClose={onClose}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      {open && (
        <>
          <div className={s["dialog-header"]}>
            <h2 id={titleId} style={{ fontSize: "var(--text-lg)" }}>
              {title}
            </h2>
            <Button variant="ghost" size="small" onClick={onClose} aria-label="Fechar">
              <IconClose />
            </Button>
          </div>
          <div className={s["dialog-body"]}>{children}</div>
          {footer && <div className={s["dialog-footer"]}>{footer}</div>}
        </>
      )}
    </dialog>
  );
}

/** Data numa célula de tabela: completa na tela larga, curta (17/12/26) no celular. */
export function DateCell({ iso }: { iso: string }) {
  const full = date(iso);
  return (
    <td className="tabular" style={{ whiteSpace: "nowrap" }}>
      <span className={s["date-wide"]}>{full}</span>
      <span className={s["date-narrow"]} aria-hidden="true">
        {full.slice(0, 6) + full.slice(8)}
      </span>
    </td>
  );
}

export const tableClass = { wrap: s["table-wrap"], table: s.table, num: s.num };
export { cx };
