# Subtitle Architecture & Workflow (Updated)

This Mermaid diagram illustrates the subtitle generation pipeline within the `BlockProcessor`. It reflects the **newly implemented Fallback architecture**, where any failure in downloading native YouTube subtitles automatically triggers the Whisper AI module to ensure no video is left without subtitles.

```mermaid
graph TD
    %% Styling Classes
    classDef startNode fill:#f59e0b,stroke:#fff,stroke-width:2px,color:#fff;
    classDef cppNode fill:#0284c7,stroke:#fff,stroke-width:2px,color:#fff;
    classDef pyNode fill:#059669,stroke:#fff,stroke-width:2px,color:#fff;
    classDef fileNode fill:#374151,stroke:#fff,stroke-width:2px,color:#fff;
    classDef endNode fill:#10b981,stroke:#fff,stroke-width:2px,color:#fff;
    classDef decision fill:#6366f1,stroke:#fff,stroke-width:2px,color:#fff;

    Start((Start BlockProcessor)):::startNode --> CheckAudio{Audio Source Type?}:::decision
    
    %% Path A: AI Generated (Script + TTS)
    CheckAudio -->|AI Script & TTS| ScriptGen[C++ ScriptGenerator]:::cppNode
    ScriptGen --> PyScript[Python: gerar_roteiro.py]:::pyNode
    PyScript -->|Phase 1| Text[Text Script User Approval]
    Text -->|Phase 2| TTS[Audio TTS & Subtitle Timestamps Calculation]
    TTS --> SubFile(legenda.srt / legenda.ass):::fileNode

    %% Path B: Local Video / Audio
    CheckAudio -->|Local File| ContEnhancerLocal[C++ ContentEnhancer]:::cppNode
    ContEnhancerLocal --> LocalAudio[Extract audio_bg.mp3]
    LocalAudio --> LocalSub{Has Native Sub?}:::decision
    LocalSub -->|Yes| SubFile
    LocalSub -->|No| PyWhisper[Python: transcrever_audio.py]:::pyNode

    %% Path C: YouTube Video
    CheckAudio -->|YouTube Link| ContEnhancerYT[C++ ContentEnhancer]:::cppNode
    ContEnhancerYT --> YTAudio[Extract audio_bg.mp3]
    YTAudio --> YTSub{Try Download<br>Native YT Subs}:::decision
    YTSub -->|Success| SubFile
    YTSub -->|Fail - Fallback| PyWhisper

    %% Transcrição Unificada via Whisper (Plano B)
    PyWhisper -->|Whisper AI Transcription| SubFile

    %% Subtitle Post-Processing
    SubFile --> SubManager[C++ SubtitleManager]:::cppNode
    SubManager -->|Fix Timing Overlaps| CorrSub(Corrected Subtitle File):::fileNode
    CorrSub -->|Load to RAM| MemSub[(Subtitles in Memory)]

    %% Fallback Mechanism for Visual Sync (Apenas se tudo der errado criticamente)
    MemSub -.-> CheckSync{Requires Web Images <br> but Subtitle is missing?}:::decision
    CheckSync -.->|Yes| Fallback[Force Auto-Subtitle Skeleton]:::cppNode
    Fallback -.-> MemSub
    CheckSync -.->|No| SyncEngine
    
    %% Final Sync / Timeline Building
    MemSub ===> SyncEngine[C++ TimelineBuilder]:::cppNode
    SyncEngine ===>|Uses timestamps to drop <br> Images & Video Cuts perfectly| Output((Visual Timeline Synced)):::endNode
```
