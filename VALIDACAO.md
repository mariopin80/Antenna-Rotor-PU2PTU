# Validação — Windows 1.5.2 / Arduino 1.2 — 03/12/2026

- 65 testes Python passaram em Linux com Tk 8.6, controladora simulada e portas seriais virtuais. O teste nativo de ícones usa a API `WM_GETICON` do Windows.
- Em 980 × 720, nas escalas de 100%, 125% e 150%, a interface foi testada nos cinco idiomas. Os controles do topo couberam na ordem proposta e a confirmação do destino permaneceu acessível ao rolar a lateral.
- A prévia abaixo do mapa apresentou a rota selecionada e o azimute usado para confirmar o giro. O registro conservou os eventos ao recolher, permitiu rolar o histórico, e a preferência de visibilidade do QRZ.com foi migrada e salva.
- Os 25 cenários de firmware passaram com entradas e saídas simuladas.
- O instalador Windows x64 passou pelo teste de integridade, pela extração com 7-Zip e pela conferência da versão PE 1.5.2.0, do runtime, dos ícones, dos dois atalhos e dos 12 módulos empacotados. O hash está no [manifesto de build](Windows/Instalador/BUILD_MANIFEST.json).

---

# Validação — Windows 1.5.1 / Arduino 1.2 — 03/12/2026

- 65 testes Python passaram em Linux com Tk 8.6, controladora simulada e portas seriais virtuais. O teste de ícones pela API `WM_GETICON` exige Windows.
- Em 980 × 720 com escalas de 100%, 125% e 150%, os cinco idiomas exibiram o azimute em 42 pt, os comandos manuais, o campo de ângulo e as seis memórias sem rolagem. Conectar/Desconectar e Configurações couberam lado a lado no cabeçalho do mapa.
- Eventos de roda sobre campos e botões rolaram apenas o painel sob o ponteiro, sem alterar valores de listas. A roda sobre o mapa ajustou o zoom. Os testes também cobriram a troca entre Grid, Indicativo e DXCC, a prévia compartilhada e a confirmação antes do movimento.
- Os 25 cenários de firmware passaram com entradas e saídas simuladas.
- O instalador passou pelo teste de integridade e pela extração com 7-Zip. Foram conferidos a versão PE 1.5.1.0, a arquitetura x64, os ícones, os 12 módulos empacotados, o runtime e os dois launchers. O hash está no [manifesto de build](Windows/Instalador/BUILD_MANIFEST.json).

---

# Validação — Windows 1.5.0 / Arduino 1.2 — 02/12/2026

- 64 testes Python passaram com Tk e portas seriais virtuais em Linux. A consulta nativa `WM_GETICON` exige Windows.
- O teste da interface verificou os cinco idiomas, Park e offset, seleção DXCC, comutação de rotas sem movimento, mudança de interface N1MM+ para todas as interfaces, recebimento de outro IPv4 de loopback e envio de posição na porta UDP 13010.
- Os perfis DCU-1, DCU-1 (AI1), EasyComm II e SPID Rot1Prog rodaram com controladoras simuladas em portas seriais virtuais. A suíte verificou a codificação em todos os perfis novos, a validação de quadros e o encerramento por falta de resposta. Os perfis PU2PTU e GS-232A/B também passaram.
- Gpredict 2.3 (build `c596101`) rastreou o AO-91 em passagem simulada pelo **Time Controller**, com o rotor em simulação no TCP 4533. O cliente leu o azimute simulado e os 12° configurados de elevação fixa enquanto comandava azimute com elevações variáveis. Atualizações abaixo da tolerância não repetiram a partida.
- WSJT-X 2.7.0 enviou o destino selecionado ao Rotor em UDP 2237. O indicativo e o grid apareceram na prévia e o motor simulado permaneceu parado até confirmação.
- A suíte TCP cobriu fragmentação, lotes de comandos, respostas inválidas, arbitragem entre clientes, parada local, desconexão, perda de atualizações e falhas. Os 25 cenários de firmware também passaram.
- O instalador Windows x64 passou por extração, comparação com os fontes, inspeção das versões PE e dos ícones, conferência do runtime, validação dos dois launchers e SHA-256. O resultado está em [BUILD_MANIFEST.json](Windows/Instalador/BUILD_MANIFEST.json).
- A revisão removeu imports e traduções sem referências, reaproveitou a fila serial e centralizou a versão dos recursos PE do instalador. O firmware 1.2 e os sketches históricos foram revisados junto aos testes e suas versões foram preservadas.
- Permanecem pendentes a execução do instalador no Windows, o teste do N1MM+ a partir de outro PC físico e a bancada com controladoras reais.

---

# Validação — Windows 1.4.3 / Arduino 1.2 — 02/12/2026

- 55 testes Python passaram em Linux com Tk e simulação. O teste de ícones com `WM_GETICON` exige Windows.
- O teste de conta do QRZ.com cobriu login aceito, bloqueio de acesso XML, resposta sem localização, credenciais recusadas e falha de certificado com respostas simuladas. O teste também conferiu o uso das credenciais do formulário antes de aplicar e o descarte da resposta se os campos forem editados durante a consulta.
- A geometria foi verificada em 100%, 125% e 150%. Os testes cobriram limites da divisória, restauração da largura, dimensões das configurações e dos campos de memória e leitura de nomes de sete caracteres nos botões.
- 25 cenários do firmware Arduino passaram com entradas e saídas simuladas.
- O instalador x64 passou pela extração com 7-Zip, pelo confronto dos fontes empacotados e pela verificação do runtime, do Truststore, dos metadados de versão e do SHA-256.

---

# Validação — Windows 1.4.2 / Arduino 1.2 — 01/12/2026

- 53 testes Python passaram em Linux com Tk, simulação e portas seriais virtuais. O teste de ícones com `WM_GETICON` exige Windows.
- Apontamento e parada passaram por datagramas UDP locais nas portas `12040` e `12041`. O teste de interface cobriu a troca de porta ao aplicar e a preservação da configuração em caso de conflito.
- Os testes cobriram edição e migração das memórias, visibilidade dos modos de apontamento, cores dos percursos e da legenda e respostas simuladas do QRZ.com.
- 25 cenários do firmware Arduino passaram com entradas e saídas simuladas.
- O instalador Windows x64 foi extraído com 7-Zip. O manifesto registra o SHA-256 e o tamanho do arquivo.

---

# Validação — Windows 1.4.1 / Arduino 1.2 — 01/12/2026

- 48 testes Python passaram em Linux com Tk e simulação. O teste de ícones pela API `WM_GETICON` exige Windows.
- A interface permitiu reabrir Comunicação com o rotor simulado conectado. As quatro seções e os botões de aplicação ficaram visíveis nos cinco idiomas a 980 × 720, com escala de 150% e painel de configurações de 343 px.
- O teste de QRZ.com simulou uma senha recusada, a alteração pelo formulário e uma busca bem-sucedida. Também verificou a remoção da conta e a proteção contra uma resposta antiga da sessão substituída.
- 25 cenários do firmware Arduino passaram com entradas e saídas simuladas.
- O instalador x64 passou por extração e 34 verificações estáticas, incluindo versão, bibliotecas, atalhos e integridade dos arquivos contra os fontes.
- A execução nativa do instalador no Windows e a autenticação em uma conta real do QRZ.com permanecem pendentes.

---

# Validação — Windows 1.4.0 / Arduino 1.2 — 01/12/2026

- 47 testes Python aprovados em Linux com Tk e duas variantes seriais GS-232 exercitadas por portas virtuais. A verificação `WM_GETICON` exige Windows.
- A suíte cobriu apontamento e parada pelo N1MM+ com datagramas UDP no computador, supressão de giro ao cruzar o Norte, gravação e uso de posições salvas e busca com respostas simuladas do QRZ.com.
- A interface foi testada a 980 × 720 nas escalas de 100%, 125% e 150%. Os testes conferiram grid de oito caracteres, legenda das rotas, uso da posição lida e ajuste do raio do cone.
- 25 cenários do firmware Arduino aprovados com entradas e saídas simuladas.
- Instalador extraído com 7-Zip e aprovado em 34 verificações estáticas, incluindo arquivos idênticos aos fontes, identificadores de versão, runtime x64, ícones, atalhos e SHA-256.
- A instalação nativa em Windows, os ensaios em controladoras físicas e a consulta autenticada ao QRZ.com permanecem pendentes.

Use `python -m unittest discover -s Testes -v` com `ROTOR_TEST_UI=1` e um display ativo. Para os cenários do firmware, execute `python Testes/executar_firmware.py`.

---

# Validação — Windows 1.3.1 / Arduino 1.2 — 01/12/2026

- 40 testes Python aprovados em Linux com Tk e porta serial virtual. O teste `WM_GETICON` exige Windows.
- 25 cenários do firmware aprovados com entradas e saídas simuladas.
- Interface testada em 980 × 720 com escalas Tk equivalentes a 100%, 125% e 150%. Os testes cobrem destino por clique a mais de 3.000 km, arraste, seleção da estação, prévia de apontamento, cor dos comandos e perda de telemetria.
- Instalador íntegro na extração NSIS e aprovado em 31 verificações estáticas. Conteúdo conferido contra os fontes, com runtime CPython e Tcl/Tk para Windows x64, duas entradas de inicialização e ícones.
- A execução do instalador no Windows e o ensaio no rotor físico permanecem pendentes.

Para repetir, execute `python -m unittest discover -s Testes -v` com `ROTOR_TEST_UI=1` e um display ativo. Para os cenários do firmware, execute `python Testes/executar_firmware.py`.

---

# Validação — Windows 1.3.0 / Arduino 1.2 — 20/10/2026

## Resultado

- Suíte Python: **35 casos, 34 aprovados e 1 ignorado** por exigir janela nativa Windows.
- Firmware real com IO substituído: **25 cenários aprovados**.
- Compilação para Arduino Uno com core AVR real e bibliotecas Adafruit: **aprovada**, 41 unidades de compilação; programa 27.498 bytes e dados estáticos 1.073 bytes.
- Inspeção visual em português, inglês, espanhol, alemão e russo, incluindo configuração dentro da janela e mosaicos OpenStreetMap reais da vista atual.
- Instalador Windows x64 gerado e inspecionado estaticamente conforme o manifesto de build.

Ambiente Python 3.12, Pillow 12.3.0, GeographicLib 2.1, pySerial 3.5 e Tk em Linux. Os testes de GUI usam display virtual. O rotor físico e uma máquina Windows não estavam disponíveis; compilação e simulação não comprovam execução nesses ambientes.

## Interface e comunicação

Mantidas as regressões de grid locator, geodésicas WGS84, projeção/antimeridiano, escala, cache HTTP, mistura RGBA do cone, fila de STOP, validação serial, ícones e parada por soltura/perda de foco.

Verificações específicas desta atualização:

- Coluna esquerda com 234 px (60% dos 390 px anteriores) e mapa usando o espaço restante.
- Configuração como Frame da janela principal, sem nova Toplevel; dados inválidos sinalizados no próprio formulário.
- Feixe −3 dB no formulário da estação; alternar idioma preserva valores em edição e salvar não inicia movimento.
- Catálogos dos cinco idiomas completos e com os mesmos parâmetros de formatação.
- Persistência do idioma, migração de configurações anteriores e ausência de restauração de velocidade antiga do computador.
- Simulação com os seis tetos de PWM; seleção pendente impede novos comandos até a confirmação.
- Modo 5 bloqueia controles de movimento/alteração remota do limite; STOP continua disponível.
- Transporte pySerial real sobre pseudo-terminal com identidade protocolo 2, consulta/alteração de SPEED, pacotes fragmentados e reinício da placa.
- Cone ocultado ao desconectar, atalhos do teclado sem movimento dentro de campos e regressões dos ícones preservadas.

As capturas `Interface_1.3.png` e `Configuracao_1.3.png` são simulações em Linux. Usam centro do grid GG66dr, destino GG67aa e apontamento de 325°; esses dados não são gravados como estação padrão. O primeiro uso continua exigindo configurar a estação.

## Firmware

Os 25 cenários incluem os testes anteriores de parser, watchdog de comunicação, fim de curso, sensor, prioridade local, travamento, duração máxima, inversão e trajetória automática, além de:

- Todos os seis níveis em botões físicos, JOG nos dois sentidos e automático.
- Redução imediata do teto durante movimento e aumento gradual sem salto ao máximo.
- Identidade 1.2/protocolo 2 e validação estrita de SPEED.
- Gravação/restauração em dois registros EEPROM, ausência de regravação do mesmo nível, 300 gravações cruzando a volta do contador e recuperação após interrupção de escrita.
- EEPROM virgem iniciando em 6 e registros inválidos adotando 1.
- Entrada no menu parado, liberação dos botões, alteração por toque, salvamento e bloqueio de movimento até soltura.
- Dois botões durante movimento parando sem abrir menu; falha de sensor continua protegendo mesmo no menu.

Os sketches 1.0 e 1.1 permanecem preservados. O corte final do PWM mínimo e o ajuste geral de desaceleração não foram alterados nesta versão. Os limites eletrônicos continuam dependendo da calibração e do sensor da montagem.

## Repetir

```sh
python -m unittest discover -s Testes -v
python Testes/executar_firmware.py
```

Para incluir GUI, defina `ROTOR_TEST_UI=1` e use um display disponível. Em PowerShell:

```powershell
$env:ROTOR_TEST_UI='1'
py -3 -m unittest discover -s Testes -v
```

Pseudo-terminais exigem POSIX; WM_GETICON exige Windows. Testes de mapa não usam a rede; a inspeção visual de OSM foi separada, apenas para a vista atual. Nenhum cache é distribuído.

Para compilar o firmware, abra o sketch 1.2 na IDE Arduino com placa Uno e as bibliotecas do guia. Os testes nativos usam g++ e não substituem essa compilação AVR.

## Instalador e limites

A receita usa CPython 3.12.10 Windows x64, Tcl/Tk oficial, wheels Windows fixados por SHA-256, Pynsist 2.8, LIEF 0.17.6 e NSIS 3.09. O pacote contém os cinco módulos da aplicação, traduções, assets e dependências. O manifesto registra o instalador e o host com seus hashes.

A inspeção confere integridade do arquivo, identidade x64, recursos de ícone, módulos idênticos aos fontes, ausência de extensões Linux, imports das DLLs e presença do runtime. O host e os atalhos preservam a correção de ícones da 1.2.1. A instalação/remoção e os ícones exibidos no Windows precisam de confirmação nesse sistema.

Não houve ensaio mecânico, medição de velocidade, torque, precisão ou diagrama de radiação. O teto é PWM, não uma velocidade física regulada. O cone representa orientação e abertura, sem prever cobertura. O primeiro ensaio deve começar no modo Simulação e depois seguir o guia de bancada do firmware.
