import type { Metadata } from "next";
import { LegalPage } from "@/components/legal-page";
import { BRAND } from "@/lib/config";
import { REFUND_POLICY } from "@/lib/faq";

export const metadata: Metadata = { title: "Termos de uso" };

export default function TermsPage() {
  return (
    <LegalPage title="Termos de uso" updated="dezembro de 2026">
      <section>
        <h2>1. Aceitação</h2>
        <p>Ao criar uma conta ou usar o {BRAND}, você concorda com estes Termos de uso e com a Política de privacidade. Se não concordar, não utilize o serviço.</p>
      </section>
      <section>
        <h2>2. O serviço</h2>
        <p>O {BRAND} oferece ferramentas de inteligência artificial para gerar cortes de vídeo (Criar Clipes) e vídeos e animações 3D (Criar Vídeo 3D). Os resultados são gerados por modelos de IA e podem variar.</p>
      </section>
      <section>
        <h2>3. Conta</h2>
        <ul>
          <li>Você é responsável pela segurança da sua senha e por toda atividade na sua conta.</li>
          <li>Podemos bloquear contas que violem estes termos, com registro do motivo.</li>
        </ul>
      </section>
      <section>
        <h2>4. Créditos</h2>
        <ul>
          <li>O uso do serviço é pago com créditos adquiridos em pacotes, via Pix ou cartão.</li>
          <li>Os créditos <strong className="text-fg">não expiram</strong> e não são transferíveis nem conversíveis em dinheiro.</li>
          <li>O custo em créditos de cada ação é exibido antes da confirmação. Ao iniciar um processamento, os créditos ficam reservados e são confirmados ao final.</li>
          <li>O consumo de créditos de cada ação, inclusive edições de texto, legenda, música, troca de imagem de cena e recortes, segue os preços vigentes na plataforma no momento da confirmação e pode variar ao longo do tempo. Regenerar uma história completa consome o valor integral.</li>
        </ul>
      </section>
      <section>
        <h2>5. Política de reembolso</h2>
        <p>{REFUND_POLICY}</p>
        <ul>
          <li>Falhas técnicas são identificadas automaticamente ou pela nossa equipe a partir dos registros do processamento.</li>
          <li>O reembolso é feito em créditos na sua carteira. Estornos de pagamentos seguem as regras do meio de pagamento e da legislação aplicável, incluindo o direito de arrependimento para créditos não utilizados.</li>
        </ul>
      </section>
      <section>
        <h2>6. Conteúdo</h2>
        <ul>
          <li>Você declara possuir os direitos sobre os vídeos e materiais enviados.</li>
          <li>É proibido gerar conteúdo ilegal, difamatório, que viole direitos de terceiros ou que se passe por pessoas reais sem autorização.</li>
          <li>Você pode usar o conteúdo gerado, inclusive comercialmente, respeitando estes termos.</li>
        </ul>
      </section>
      <section>
        <h2>7. Limitação de responsabilidade</h2>
        <p>O serviço é fornecido &quot;como está&quot;. Não garantimos resultados específicos de alcance ou engajamento.</p>
      </section>
      <section>
        <h2>8. Alterações</h2>
        <p>Podemos atualizar estes termos. Mudanças relevantes serão comunicadas no painel ou por e-mail.</p>
      </section>
    </LegalPage>
  );
}
