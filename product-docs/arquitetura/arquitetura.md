# Arquitetura do Seletor SaaS

Este é o diagrama completo do ecossistema do **Seletor SaaS**. 
Para visualizar no VS Code, certifique-se de que a extensão "Mermaid Preview" está instalada e clique no botão de preview (geralmente uma lupa ou botão direito -> "Mermaid: Preview").

```mermaid
graph TD
    %% Definição de Classes de Estilo
    classDef mestre fill:#0c4b33,stroke:#fff,stroke-width:2px,color:#fff;
    classDef worker fill:#0284c7,stroke:#fff,stroke-width:2px,color:#fff;
    classDef externo fill:#f59e0b,stroke:#fff,stroke-width:2px,color:#fff,shape:rect;
    classDef frontend fill:#6b7280,stroke:#fff,stroke-width:2px,color:#fff;

    %% Atores Externos
    User((Usuário / Cliente))
    MercadoPago[Mercado Pago]:::externo
    LLM[Gemini / OpenAI APIs]:::externo

    %% Frontend e Vendas
    subgraph Interfaces [Interfaces do Usuário]
        Site[Landing Page - GitHub Pages]:::frontend
        App[App Desktop - C++ wxWidgets]:::frontend
    end

    %% O Cérebro (Estoque Central)
    subgraph Nuvem [Estoque Central - Master Node]
        Django[Django Backend API]:::mestre
        DB[(Banco de Dados PostgreSQL)]
        LB{Load Balancer<br>Inteligente}
    end

    %% A Força Bruta (Fazenda de Renderização)
    subgraph Fazenda [Fazenda de Processamento - On-Premise]
        Motor1[Motor FastAPI<br>IP: 10.7.222.252]:::worker
        Motor2[Motor FastAPI<br>IP: 10.7.222.214]:::worker
        MotorN[Outros Motores da Rede...]:::worker
        
        subgraph Pipeline [Módulo Interno do Worker Stateless]
            Seguranca[Módulo Cython .pyd<br>Proteção de Propriedade]
            FFmpeg[FFmpeg<br>Cortes Rápidos e Stitching]
        end
    end

    %% Fluxo de Ações (Conexões)
    User -->|Acessa e Assina| Site
    User -->|Inicia Projeto| App
    
    Site -.->|Webhook Confirmação| MercadoPago
    MercadoPago -.->|Valida Pagamento| Django

    App ==>|Envia Pedido de Render| Django
    
    Django <-->|Salva Histórico| DB
    Django -->|Delega Renderização| LB
    
    LB ===>|Ping / Atribui Tarefa| Motor1
    LB ===>|Ping / Atribui Tarefa| Motor2
    LB ===>|Ping / Atribui Tarefa| MotorN

    Motor1 -.-> Pipeline
    Motor2 -.-> Pipeline

    Pipeline <-->|Envia Prompt / Análise| LLM
    Pipeline ===>|Devolve video_final.mp4<br>via HTTP POST| Django

```