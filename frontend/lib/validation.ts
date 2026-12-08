import { z } from "zod";

export const emailSchema = z.string().trim().min(1, "Informe seu e-mail").email("E-mail inválido");

export const strongPassword = z
  .string()
  .min(8, "A senha deve ter pelo menos 8 caracteres")
  .max(128, "A senha deve ter no máximo 128 caracteres")
  .refine((v) => /[A-Za-zÀ-ÿ]/.test(v) && /\d/.test(v), "A senha deve conter letras e números");
