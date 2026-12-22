import type { Metadata } from "next";
import { LegalPage } from "@/components/legal-page";
import { BRAND } from "@/lib/config";

export const metadata: Metadata = { title: "Política de privacidade" };

export default function PrivacyPage() {
  return (
    <LegalPage title="Política de privacidade" updated="dezembro de 2026">
      <section>
        <h2>1. Dados coletados</h2>
        <ul>
          <li>Cadastro: nome, e-mail e senha (armazenada de forma criptografada).</li>
          <li>Boas-vindas: tipo de uso, objetivos, ferramentas de interesse, principal dificuldade e, se você quiser informar, como nos conheceu. Exceto a origem, essas respostas podem ser alteradas em Configurações.</li>
          <li>Uso: projetos, vídeos enviados, roteiros, histórico de jobs e transações de créditos.</li>
          <li>Pagamentos: processados pelo provedor de pagamento; não armazenamos dados completos de cartão.</li>
        </ul>
      </section>
      <section>
        <h2>2. Finalidade</h2>
        <p>Usamos os dados para operar o {BRAND}, entender seus objetivos e personalizar sua experiência, processar seus vídeos com provedores de IA, prevenir fraudes, cumprir obrigações legais e oferecer suporte.</p>
      </section>
      <section>
        <h2>3. Compartilhamento</h2>
        <p>Compartilhamos apenas o necessário com provedores de infraestrutura, IA e pagamento, sob contratos de confidencialidade. Não vendemos seus dados.</p>
      </section>
      <section>
        <h2>4. Seus direitos (LGPD)</h2>
        <p>Você pode solicitar acesso, correção, portabilidade ou exclusão dos seus dados a qualquer momento pelo suporte.</p>
      </section>
      <section>
        <h2>5. Segurança e cookies</h2>
        <p>Usamos cookies essenciais (httpOnly) para manter sua sessão. Aplicamos criptografia em trânsito e controles de acesso.</p>
      </section>
    </LegalPage>
  );
}
