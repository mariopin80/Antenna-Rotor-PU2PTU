# Histórico

As versões do aplicativo Windows e do firmware são independentes.

## Windows 1.5.2 / firmware 1.2 — 03/12/2026

- Barra superior com Park, Velocidade máxima, Conectar/Desconectar e Configurações nessa ordem. #52 #57
- Confirmação do apontamento do destino na parte fixa da barra esquerda. #53
- Prévia compartilhada com azimute, distância e escolha da rota abaixo do mapa. #54
- Registro de eventos recolhível abaixo do mapa. #55
- Opção de visibilidade da busca por indicativo na seção QRZ.com, com migração da preferência anterior e remoção da aba Barra lateral. #56

## Windows 1.5.1 / firmware 1.2 — 03/12/2026

- Rolagem por roda do mouse na barra lateral e nas configurações. Sobre o mapa, a roda ajusta o zoom. #46
- Botão e estado da conexão ao lado de Configurações no cabeçalho do mapa. #47
- Remoção do subtítulo de controle de azimute e redução da altura do visor, com o valor numérico em 42 pt. #48 #49
- Campo de ângulo e seis memórias acima dos ajustes, com azimute e comandos manuais sempre visíveis. #50
- Seletor Grid, Indicativo e DXCC com prévia compartilhada com o mapa e escolha da rota antes de confirmar. #50

## Windows 1.5.0 / firmware 1.2 — 02/12/2026

- Recepção N1MM+ por IPv4 local ou LAN, indicação do último comando e retorno opcional de posição. #36
- Perfis DCU-1, DCU-1 (AI1), EasyComm II e SPID Rot1Prog. #37
- Prefixos e entidades DXCC consultáveis offline com coordenadas de referência. #38
- Antena bidirecional, seleção do menor giro viável e dois feixes no mapa. #39
- Prévia do destino informado pelo WSJT-X com confirmação de apontamento. #40
- Estacionamento configurável com ação dedicada no painel. #41
- Offset entre a referência mecânica e o azimute da antena. #42
- Servidor Hamlib rotctld para rastreamento em azimute com Gpredict. #43
- Alternância SP/LP na prévia do destino, com percurso selecionado em destaque. #44
- Limpeza de imports, textos abandonados e código duplicado de controle serial e empacotamento.

## Windows 1.4.3 / firmware 1.2 — 02/12/2026

- Validação nativa dos certificados HTTPS do QRZ.com no Windows.
- Botão **Testar conta** em Configurações para verificar o login e a disponibilidade de localização.
- Nomes de até sete caracteres e botões de memória com duas linhas e tamanho uniforme.
- Limites de largura para a barra lateral e o painel de configurações, com campos de memória compactos.

## Windows 1.4.2 / firmware 1.2 — 01/12/2026

- Diagnósticos específicos na consulta ao QRZ.com, com maior tempo de espera para o serviço XML.
- Porta UDP do N1MM+ configurável, com `12040` como padrão.
- Edição do azimute e do nome de até cinco caracteres para cada uma das seis memórias.
- Short path em azul e long path em vermelho, com legenda correspondente.
- Escolha dos modos de apontamento visíveis na barra lateral.

## Windows 1.4.1 / firmware 1.2 — 01/12/2026

- Acesso permanente a Estação, Comunicação, QRZ.com e N1MM+ em Configurações, com retorno à última seção aberta.
- Troca e remoção da conta QRZ.com pelo próprio aplicativo, inclusive após senha recusada.

## Windows 1.4.0 / firmware 1.2 — 01/12/2026

- Perfis seriais PU2PTU, GS-232A e GS-232B com porta COM e taxa configuráveis.
- Botão único de conexão com indicação do estado, protocolo, porta e taxa.
- Apontamento e parada pelo N1MM+ com opção de manter a posição dentro do feixe.
- Grids Maidenhead de até oito caracteres, seis posições salvas e busca de indicativos no QRZ.com.
- Short path e long path com legenda, ajuste independente do raio do cone e botões da configuração alinhados à esquerda.

## Windows 1.3.1 / firmware 1.2 — 01/12/2026

- Ajuste da largura da lateral, azimute e comandos manuais fixos e realce verde de ESQ/DIR em uso.
- Seleção de coordenadas da estação pelo mapa e validação do método escolhido.
- Arraste, visão global, seleção de destino e enquadramento da estação e do alvo.
- Zoom independente da direção e da abertura do feixe, geodésica completa e estado de carregamento do mapa.
- Prévia de destino sincronizada com o apontamento e campo de ângulo independente.
- Estado desconhecido na perda de telemetria e nova consulta com prazo para confirmação inicial da velocidade.

## Windows 1.3.0 / firmware 1.2 — 20/10/2026

- Coluna de comandos reduzida de 390 para 234 px, com rolagem quando necessário.
- Configuração da estação e abertura total −3 dB dentro da janela principal.
- Português, inglês, espanhol, alemão e russo com seleção por bandeiras e idioma salvo.
- Limite de PWM em seis níveis na interface, aplicado globalmente pelo Arduino.
- Menu local com ambos os botões por dois segundos, ajuste ESQ/DIR, confirmação conjunta e bloqueio até soltura.
- Dois botões durante movimento continuam parando imediatamente, sem abrir o menu.
- Persistência EEPROM com dois registros e sincronização do nível ao conectar.
- Protocolo 2 com SPEED?, SPEED,n e novo estado de configuração; exige atualizar aplicativo e firmware juntos.
- Instalador Windows 1.3.0 mantendo o host e os ícones da correção 1.2.1.
- Novos testes de idiomas, interface, comunicação, limites e EEPROM; sketches antigos preservados.

## Windows 1.2.1

- Correção da aplicação do ícone ao título da janela e à barra de tarefas.
- Executável de inicialização `Rotor_PU2PTU.exe` com ícone e metadados próprios.
- Aplicação dos ícones pequeno e grande ao HWND externo do Tk.
- Atalhos atualizados e log de inicialização para diagnóstico.

## Windows 1.2

- Mapa OpenStreetMap centrado na estação e escala ajustável.
- Estação definida por coordenadas ou grid locator.
- Cone transparente de apontamento, com largura total de −3 dB e opacidade configuráveis.
- Cálculo de direção/distância e apontamento por grid de até 6 caracteres.
- Ícone do aplicativo e instalador com runtime incluído.

## Firmware 1.1 e interface USB

- Comunicação serial para identificação, telemetria, JOG, STOP e MOVE.
- Controle remoto com prioridade dos botões físicos e parada por perda de comunicação.
- Aceleração e desaceleração para apontamento automático.
- Ajuste da aproximação para 30° e passo de redução de PWM 1.
- Correção dos protótipos automáticos de funções na IDE Arduino.

## Firmware 1.0

- Versão original fornecida pelo autor, preservada no repositório.
