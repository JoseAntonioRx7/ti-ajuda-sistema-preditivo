import { useState } from "react";

import type { Schemas } from "../api/client";
import { useCompany } from "../companies/CompanyContext";
import { plural } from "../lib/format";
import { Badge, Button, Dialog, Notice, TextField, type Tone } from "../ui";
import { IconCheck } from "../ui/icons";
import { matchRecommendation, useDecide, useTodayDiagnosis, type Decision } from "./queries";
import s from "./dashboard.module.css";

type Suggestion = Schemas["SuggestionRead"];

const PRIORITY: Record<Suggestion["priority"], { tone: Tone; label: string }> = {
  high: { tone: "critical", label: "Urgente" },
  medium: { tone: "warning", label: "Atenção" },
  low: { tone: "info", label: "Organização" },
};

const STATUS_LABEL: Record<Exclude<Decision, "open">, string> = {
  accepted: "Você vai seguir esta sugestão",
  dismissed: "Marcada como não se aplica",
  done: "Feito",
};

function SuggestionCard({ suggestion, index }: { suggestion: Suggestion; index: number }) {
  const { canWrite } = useCompany();
  const today = useTodayDiagnosis();
  const decide = useDecide();
  const [dismissing, setDismissing] = useState(false);
  const [note, setNote] = useState("");
  const recorded = matchRecommendation(suggestion, today.data);
  const status = (recorded?.status ?? "open") as Decision;
  const priority = PRIORITY[suggestion.priority];

  function record(next: Decision, reason?: string) {
    decide.mutate(
      { suggestion, status: next, ...(reason ? { note: reason } : {}) },
      { onSuccess: () => setDismissing(false) },
    );
  }

  return (
    <article className={`${s.suggestion} rise`} style={{ animationDelay: `${index * 50}ms` }} data-status={status}>
      <header className={s.suggestionHeader}>
        <Badge tone={priority.tone}>{priority.label}</Badge>
        {status !== "open" && (
          <span className={s.decided}>
            <IconCheck size={14} /> {STATUS_LABEL[status]}
          </span>
        )}
      </header>
      <h3 className={s.suggestionTitle}>{suggestion.title}</h3>
      <p className={s.suggestionMessage}>{suggestion.message}</p>
      <ol className={s.actions}>
        {suggestion.actions.map((action) => (
          <li key={action}>{action}</li>
        ))}
      </ol>

      {decide.isError && <Notice tone="critical">{decide.error.message}</Notice>}

      {canWrite && (
        <footer className={s.suggestionFooter}>
          {status === "open" ? (
            <>
              <Button size="small" variant="primary" busy={decide.isPending} onClick={() => record("accepted")}>
                Vou seguir
              </Button>
              <Button size="small" busy={decide.isPending} onClick={() => record("done")}>
                Já fiz
              </Button>
              <Button size="small" variant="ghost" onClick={() => setDismissing(true)}>
                Não se aplica
              </Button>
            </>
          ) : (
            <Button size="small" variant="ghost" busy={decide.isPending} onClick={() => record("open")}>
              Desfazer
            </Button>
          )}
        </footer>
      )}

      <Dialog
        open={dismissing}
        title="Por que não se aplica?"
        onClose={() => setDismissing(false)}
        footer={
          <>
            <Button variant="ghost" onClick={() => setDismissing(false)}>
              Cancelar
            </Button>
            <Button variant="primary" busy={decide.isPending} onClick={() => record("dismissed", note.trim())}>
              Registrar
            </Button>
          </>
        }
      >
        <p style={{ color: "var(--ink-2)" }}>
          O motivo é opcional, mas ajuda a melhorar as sugestões para negócios como o seu.
        </p>
        <TextField
          label="Motivo"
          value={note}
          maxLength={500}
          onChange={(event) => setNote(event.target.value)}
          placeholder="Ex.: já negociei o prazo com o fornecedor"
        />
      </Dialog>
    </article>
  );
}

export function Suggestions({ items, notEvaluated }: { items: Suggestion[]; notEvaluated: string[] }) {
  if (items.length === 0 && notEvaluated.length > 0) {
    // Sem sugestão porque faltam dados ou metas: não é "tudo certo", e a tela não diz que é.
    const reasons = [...new Set(notEvaluated)];
    return (
      <div className={s.allClear}>
        <div>
          <strong>Nenhuma sugestão por enquanto</strong>
          <p>
            {plural(reasons.length, "ponto ainda não pôde ser avaliado", "pontos ainda não puderam ser avaliados")}{" "}
            por falta de movimento lançado ou de metas.
          </p>
          <details className={s.notEvaluated}>
            <summary>Ver o que falta</summary>
            <ul>
              {reasons.map((reason) => (
                <li key={reason}>{reason}</li>
              ))}
            </ul>
          </details>
        </div>
      </div>
    );
  }
  if (items.length === 0) {
    return (
      <div className={s.allClear}>
        <span className={s.allClearIcon}>
          <IconCheck size={18} />
        </span>
        <div>
          <strong>Nenhuma sugestão agora</strong>
          <p>Todos os pontos foram avaliados com os seus números e metas, e nenhum alerta foi disparado.</p>
        </div>
      </div>
    );
  }
  return (
    <div className={s.suggestions}>
      {items.map((item, index) => (
        <SuggestionCard key={`${item.code}-${item.alert_code}`} suggestion={item} index={index} />
      ))}
    </div>
  );
}
