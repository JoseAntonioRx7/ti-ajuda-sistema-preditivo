import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";

import { api, ApiError, unwrap, type Schemas } from "../api/client";
import { Button, Notice, SelectField, TextField } from "../ui";

type Segment = Schemas["CompanyCreate"]["segment"];
type Size = Schemas["CompanyCreate"]["business_size"];

const SEGMENTS: [Segment, string][] = [
  ["retail", "Comércio e varejo"],
  ["food_service", "Alimentação (restaurante, padaria, lanchonete)"],
  ["beauty_and_wellness", "Beleza e bem-estar"],
  ["professional_services", "Serviços profissionais"],
  ["technology", "Tecnologia"],
  ["health", "Saúde"],
  ["education", "Educação"],
  ["construction", "Construção e reformas"],
  ["transportation", "Transporte e entregas"],
  ["manufacturing", "Indústria e produção"],
  ["agribusiness", "Agronegócio"],
  ["other", "Outro"],
];

const SIZES: [Size, string][] = [
  ["mei", "MEI"],
  ["micro", "Microempresa (ME)"],
  ["small", "Empresa de pequeno porte (EPP)"],
  ["other", "Outro"],
];

/**
 * Cadastro da empresa no primeiro acesso. Já cria as categorias sugeridas para o
 * segmento: quem está começando não sabe montar um plano de contas, e sem categorias não
 * há como lançar.
 */
export function NewCompany() {
  const navigate = useNavigate();
  const client = useQueryClient();
  const [errors, setErrors] = useState<Record<string, string>>({});

  const create = useMutation({
    mutationFn: async (body: Schemas["CompanyCreate"]) => {
      const company = await unwrap(api.POST("/api/v1/companies", { body }));
      await unwrap(
        api.POST("/api/v1/companies/{company_id}/categories/defaults", {
          params: { path: { company_id: company.id } },
        }),
      );
      return company;
    },
    onSuccess: async (company) => {
      await client.invalidateQueries({ queryKey: ["companies"] });
      navigate(`/empresas/${company.id}`);
    },
    onError: (error) => setErrors(error instanceof ApiError ? error.fields : {}),
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setErrors({});
    create.mutate({
      name: String(data.get("name")).trim(),
      segment: String(data.get("segment")) as Segment,
      business_size: String(data.get("business_size")) as Size,
      // O "hoje" da empresa (vencimentos, projeção) segue o fuso de quem cadastra.
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "America/Sao_Paulo",
    });
  }

  return (
    <form onSubmit={submit} style={{ display: "grid", gap: "var(--s4)" }} aria-labelledby="new-company-title">
      <div>
        <h2 id="new-company-title" style={{ fontSize: "var(--text-lg)" }}>
          Cadastre o seu negócio
        </h2>
        <p style={{ color: "var(--ink-2)", marginTop: "var(--s1)" }}>
          Leva um minuto. As categorias de entradas e saídas já vêm prontas para o seu segmento.
        </p>
      </div>
      {create.isError && !Object.keys(errors).length && <Notice tone="critical">{create.error.message}</Notice>}
      <TextField label="Nome do negócio" name="name" required maxLength={150} error={errors.name} autoComplete="organization" />
      <SelectField label="Segmento" name="segment" required defaultValue="" error={errors.segment}>
        <option value="">Escolha o segmento</option>
        {SEGMENTS.map(([value, label]) => (
          <option key={value} value={value}>
            {label}
          </option>
        ))}
      </SelectField>
      <SelectField label="Porte" name="business_size" required defaultValue="" error={errors.business_size}>
        <option value="">Escolha o porte</option>
        {SIZES.map(([value, label]) => (
          <option key={value} value={value}>
            {label}
          </option>
        ))}
      </SelectField>
      <Button type="submit" variant="primary" busy={create.isPending}>
        Cadastrar e continuar
      </Button>
    </form>
  );
}
