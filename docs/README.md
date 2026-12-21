# Central de documentação do CLIPIA

Índice oficial da documentação. Tudo aqui foi conferido com o código do repositório (commit-base `b8af120`). Quando um documento e o código divergirem, **vale o código** — e o documento deve ser corrigido.

**Por onde começar:**
1. Entender o produto e o negócio → [Documento mestre](DOCUMENTACAO_COMPLETA_CLIPIA_PARA_SOCIO.md)
2. Montar o ambiente → [Onboarding do desenvolvedor](ONBOARDING.md)
3. Entender o código → [Arquitetura](ARQUITETURA.md)
4. Integrar uma API nova → [Guia de nova integração](GUIA_NOVA_INTEGRACAO.md)

## Produto e negócio
| Documento | Conteúdo |
|---|---|
| [Documento mestre do CLIPIA](DOCUMENTACAO_COMPLETA_CLIPIA_PARA_SOCIO.md) | Visão geral, público, funcionalidades e estado de cada uma, modelo de negócio, planos, decisões, riscos e conclusão executiva |

## Arquitetura
| Documento | Conteúdo |
|---|---|
| [Arquitetura técnica](ARQUITETURA.md) | Componentes, comunicação, estrutura de pastas, jobs, filas, tarefas agendadas, armazenamento, autenticação |

## Desenvolvimento
| Documento | Conteúdo |
|---|---|
| [Onboarding do desenvolvedor](ONBOARDING.md) | Acesso ao GitHub, instalação, configuração, execução, testes, branches, Pull Requests e como evitar conflitos |
| [Guia de nova integração](GUIA_NOVA_INTEGRACAO.md) | Passo a passo para criar um provider: configuração, credenciais, requisições, erros, retries, webhooks, jobs, custos, créditos, testes e produção |

## APIs e integrações
| Documento | Conteúdo |
|---|---|
| [API — contratos e regras](API.md) | Autenticação, formato de erros, idempotência, descrição dos endpoints por área, WebSocket |
| [Referência completa de endpoints](ENDPOINTS.md) | Todas as 233 rotas, geradas do código: método, rota, acesso, parâmetros, corpo, resposta e função responsável |
| [Integrações externas](INTEGRACOES.md) | Anthropic, Deepgram, Amazon Polly, Google Gemini, Runway, Asaas, Mercado Pago (legado), Google/YouTube, yt-dlp, R2, SMTP, FFmpeg e mocks |

## Banco de dados
| Documento | Conteúdo |
|---|---|
| [Arquitetura §6 — Banco de dados](ARQUITETURA.md#6-banco-de-dados) | Tabelas por grupo, relacionamentos e histórico das 18 migrations |
| [Onboarding §5.2](ONBOARDING.md#52-backend) | Como rodar e criar migrations |

## Créditos e pagamentos
| Documento | Conteúdo |
|---|---|
| [Sistema financeiro](FINANCEIRO.md) | Carteira, reserva/consumo/reembolso, idempotência, preços, planos, custos dos provedores, câmbio, Asaas e reconciliação |

## Instalação e implantação
| Documento | Conteúdo |
|---|---|
| [Onboarding do desenvolvedor](ONBOARDING.md) | Ambiente local (Docker ou serviços locais) |
| [Deploy em produção](DEPLOY.md) | Variáveis de produção, Docker Compose, proxy, escala, monitoramento, credenciais por integração, checklist |

## Testes
| Documento | Conteúdo |
|---|---|
| [Onboarding §6 — Testes](ONBOARDING.md#6-testes) | Comandos (SQLite, PostgreSQL, frontend), isolamento de rede e últimos resultados registrados |
| [Documento mestre §12](DOCUMENTACAO_COMPLETA_CLIPIA_PARA_SOCIO.md#12-testes-e-qualidade) | O que é testado com mocks e o que nunca foi validado com serviços reais |

## Segurança
| Documento | Conteúdo |
|---|---|
| [Arquitetura §7 — Segurança](ARQUITETURA.md#7-segurança-e-confiabilidade) | Proteções implementadas e pontos em aberto |
| [Documento mestre §11](DOCUMENTACAO_COMPLETA_CLIPIA_PARA_SOCIO.md#11-segurança-e-confiabilidade) | Visão para o negócio, vulnerabilidades conhecidas |

## Roadmap
| Documento | Conteúdo |
|---|---|
| [Documento mestre §14 a §16](DOCUMENTACAO_COMPLETA_CLIPIA_PARA_SOCIO.md#14-estado-atual-do-desenvolvimento) | Estado por área, problemas conhecidos e prioridades até o lançamento |

## Regras para manter esta documentação
- Mudou rota, preço, provedor ou fluxo? Atualize o documento correspondente no mesmo Pull Request.
- [ENDPOINTS.md](ENDPOINTS.md) é gerado a partir das rotas da aplicação: regenere-o quando adicionar ou remover rotas.
- Nunca escreva valores de variáveis de ambiente, chaves, tokens ou dados de usuários — apenas nomes e finalidades.
- Diferencie sempre: pronto, implementado sem validação real, parcial, simulado (mock), planejado.
