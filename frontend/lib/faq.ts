import { BRAND } from "./config";

export const REFUND_POLICY =
  "O reembolso de 100% dos créditos é feito somente em caso de falha técnica comprovada (por exemplo, erro no processamento ou em um provedor de IA). Insatisfação com o resultado criativo não gera reembolso — por isso mostramos o custo antes de cada ação e oferecemos edições gratuitas de texto, legenda e música.";

export const FAQ: { q: string; a: string }[] = [
  {
    q: `Como funcionam os créditos do ${BRAND}?`,
    a: "Você recebe créditos pelo seu plano (que se acumulam enquanto a assinatura estiver ativa) e pode comprar pacotes adicionais. Antes de cada ação mostramos exatamente quantos créditos serão consumidos.",
  },
  {
    q: "Quanto custa gerar uma história?",
    a: "O custo depende da duração (30s, 60s, 2min ou 5min) e é exibido no assistente antes da geração. A criação e edição do roteiro são gratuitas dentro do limite por projeto.",
  },
  {
    q: "Quanto custa transformar um vídeo em clips?",
    a: "O custo soma a análise do vídeo (por minuto), a geração de cada corte, as legendas e o redimensionamento, quando aplicável. A exportação simples é gratuita. O orçamento aparece antes de confirmar e, se forem gerados menos cortes, a diferença volta ao saldo.",
  },
  {
    q: "Quais formatos de vídeo posso enviar?",
    a: "Aceitamos MP4, MOV, WEBM e MKV. Os clips podem ser exportados em 9:16, 1:1 ou 16:9, com legendas automáticas.",
  },
  {
    q: "Editar um clip ou história custa créditos?",
    a: "Edições de texto, legenda e música são gratuitas. Trocar a imagem de uma cena ou recortar um clip tem custo reduzido, e regenerar a história inteira custa o valor integral. O custo é sempre mostrado antes de salvar.",
  },
  { q: "Qual é a política de reembolso?", a: REFUND_POLICY },
  {
    q: "Quais formas de pagamento são aceitas?",
    a: "Pix (aprovação em instantes) e cartão de crédito. Os créditos são liberados assim que o pagamento é aprovado.",
  },
  {
    q: "Posso usar os vídeos comercialmente?",
    a: "Sim. Você é responsável pelos direitos do material enviado e o conteúdo gerado pode ser usado nas suas redes e campanhas, conforme os Termos de Uso.",
  },
];
