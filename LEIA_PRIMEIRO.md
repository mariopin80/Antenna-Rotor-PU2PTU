# Rotor PU2PTU — Windows 1.5.2 / Arduino 1.2

Autor: Mario Pin – PU2PTU

O botão **Configurações** dá acesso aos ajustes de estação, comunicação, QRZ.com, N1MM+, WSJT-X, Hamlib/Gpredict e memórias. A última seção aberta é retomada ao voltar às configurações durante a mesma execução.

## Instalar ou atualizar

1. Feche o aplicativo aberto.
2. Para usar a controladora PU2PTU com **Arduino Uno**, verifique se o firmware é 1.2. O sketch completo está em `Arduino/rotor_1_2/rotor_1_2.ino` e o guia de gravação em `Arduino/GUIA_FIRMWARE_1.2.md`.
3. Execute **Rotor_PU2PTU_1.5.2_Setup_x64.exe** em Windows 10/11 x64. Use a mesma pasta para atualizar.
4. Abra pelo atalho **Rotor PU2PTU**. Para experimentar sem Arduino, use **Rotor PU2PTU - Simulacao** no menu Iniciar.
5. Abra **Configurações → Comunicação**. Selecione o protocolo, a porta serial e a taxa da controladora. Clique **Aplicar configurações** e depois **Conectar** ao lado de **Configurações**. Feche o Monitor Serial da IDE antes de abrir uma conexão com o Uno.

O instalador inclui Python, Tcl/Tk e as bibliotecas. O perfil **PU2PTU** utiliza o firmware 1.2 com protocolo USB 2, identificação, telemetria e ajuste de PWM a **115200 baud**. Os perfis **GS-232A** e **GS-232B** sugerem **9600 baud** e usam a posição recebida para o azimute e o cone. Ajuste a taxa conforme a controladora. Os perfis GS-232 controlam azimute por comandos de grau inteiro. As opções DCU-1, EasyComm II e SPID estão descritas na [tabela de perfis seriais](PROTOCOLO.md#perfis-seriais-de-terceiros).

A pasta inicial é `%LOCALAPPDATA%\Programs\RotorPU2PTU`, por usuário. As configurações anteriores são reutilizadas em `%APPDATA%\RotorPU2PTU`; o desinstalador preserva essa pasta. Não é necessário Python instalado para usar o instalador.

Para executar pelos fontes, instale Python 3.11/3.12 com Tcl/Tk e execute `Windows/INSTALAR.bat`, depois `Windows/INICIAR.bat` ou `Windows/SIMULAR.bat`.

## Painel de comandos e idiomas

A coluna esquerda começa com 390 px na escala padrão. Arraste a divisória para ajustar a largura entre cerca de 260 e 390 px, conforme a escala da tela. O azimute e os botões **ESQ**, **PARAR** e **DIR** ficam na parte fixa. Logo abaixo ficam o campo de ângulo, as seis memórias e a busca de destino. Use a roda do mouse sobre a barra lateral ou sobre as configurações para rolar o painel sob o cursor. Enquanto você pressiona **ESQ** ou **DIR**, o botão correspondente fica verde.

A barra superior reúne **Estacionar (Park)**, **Velocidade máxima** no perfil PU2PTU, **Conectar/Desconectar** e **Configurações**. Em **Configurações → QRZ.com**, use **Mostrar busca por indicativo na barra lateral** para exibir ou ocultar a opção **Indicativo**.

As pequenas bandeiras no canto inferior direito selecionam inglês (EUA), português (Brasil), espanhol (Espanha), alemão (Alemanha) e russo (Rússia). A troca é imediata e não apaga campos em edição. O idioma fica salvo entre execuções; os códigos do protocolo e os dados da estação independem dele.

## Configurar a estação e o feixe

Clique **Configurações → Estação** no alto do mapa. O formulário aparece na própria janela, no lugar do mapa, e contém:

- Nome ou indicativo da estação.
- Coordenadas WGS84 em graus decimais, com Sul e Oeste negativos. Digite os valores usando ponto ou vírgula ou use **Selecionar no mapa**. Um clique preenche as coordenadas no formulário.
- Grid Maidenhead de 2, 4, 6 ou 8 caracteres, como `GG66dr12`. O cálculo usa o centro da célula.
- **Abertura total do feixe −3 dB**, de 1° a 360°. Por exemplo, 60° corresponde a ±30° em relação ao centro.

- **Offset de azimute** entre −180° e +180°. O valor é somado à leitura mecânica. Se o rotor indica 350° quando a antena está alinhada com o Norte verdadeiro, use +10°. O programa subtrai o mesmo valor ao calcular a posição mecânica para o rumo solicitado.
- **Antena bidirecional** desenha dois feixes a 180°. Para ângulos, memórias, comandos do logger e rastreamento TCP, o programa seleciona o menor giro mecânico viável. O apontamento de uma rota SP ou LP e o estacionamento usam o eixo principal.
- **Azimute de estacionamento** habilita o botão **Estacionar (Park)** quando a controladora está pronta e tem telemetria. Deixe o campo vazio para desativar. **PARAR**, Esc ou controle local interrompem o movimento.

**Aplicar configurações** salva e volta ao mapa. **Cancelar** descarta o rascunho. Se preferir voltar do seletor sem escolher um ponto, clique em **Voltar à configuração**. Abrir a configuração solicita parada e bloqueia comandos de movimento durante a edição.

O Norte fica para cima. A calibração do rotor deve usar Norte verdadeiro para coincidir com o mapa. Configurações da estação, mapa, conexão, N1MM+ e posições salvas ficam em `%APPDATA%\RotorPU2PTU\mapa.json`.

## Integração com N1MM Logger+

Em **Configurações → N1MM+**, habilite a recepção. Para uso no mesmo PC, mantenha `127.0.0.1`. Para outro computador, informe o IPv4 local da máquina ligada ao rotor ou `0.0.0.0` para todas as interfaces. No N1MM+, abra **Configurer → Broadcast Data → Rotor** e informe o destino, por exemplo `192.168.1.20:12040`. O padrão documentado pelo logger é UDP 12040. O campo **Nome do rotor** pode filtrar comandos pelo **Rotor Description**. [Documentação do N1MM+](https://n1mmwp.hamdocs.com/setup/interfacing/#rotator-udp-packet-information)

Use **Alt+J** para apontar e **Ctrl+Alt+J** para parar. O painel informa a origem e o último comando aceito pelo filtro. Para devolver posição, preencha o IPv4 da máquina do logger em **IPv4 para enviar posição** e habilite **Display Rotors Responding From Network** no N1MM+. O aplicativo envia `rotorname@rotorheading` em UDP 13010 com a posição medida e corrigida. Use um nome correspondente ao do logger para receber posição mesmo antes do primeiro comando.

O campo **Offset de azimute** do Rotor PU2PTU é a referência para os comandos recebidos. Mantenha o offset do rotor no logger em zero. A busca pelo menor giro vale quando a estação está configurada como bidirecional ou o logger envia a flag bidirecional. A opção **Manter posição** usa metade da abertura total em cada lado do eixo de cada lóbulo aplicável.

## Integração com WSJT-X

1. Em **Settings → Reporting** do WSJT-X, informe **UDP Server** e porta. Para o mesmo computador, use `127.0.0.1:2237`.
2. Habilite a recepção em **Configurações → WSJT-X** com a mesma porta. Se outro receptor UDP usa essa porta na mesma interface, use uma porta livre para o Rotor ou um encaminhador de datagramas.
3. Selecione a estação DX no WSJT-X. Use **Prévia do destino WSJT-X**, confira a rota e mande apontar. Um grid DX válido tem prioridade. Sem grid, a busca por indicativo pode usar a conta QRZ.com configurada.

O destino vem da mensagem UDP **Status** com os campos DX Call e DX Grid. Decodificações e mensagens repetidas podem atualizar a interface do WSJT-X, mas o rotor se move somente após a confirmação no Rotor PU2PTU. [Especificação UDP do WSJT-X](https://github.com/WSJTX/wsjtx/blob/master/Network/NetworkMessage.hpp)

## Rastrear com Gpredict

1. No Rotor PU2PTU, conecte uma controladora com telemetria ou abra a simulação. Em **Configurações → Hamlib / Gpredict**, habilite `rotctld`. O padrão é TCP `127.0.0.1:4533`.
2. Em **Edit → Preferences → Interfaces → Rotators** do Gpredict, adicione o host e a porta. Use azimute **0° a 360°** e elevação **0° a 90°** nos controles do Gpredict. Abra **Antenna Control**, selecione o rotor, ajuste o ciclo para 500 ms, clique **Engage** e habilite **Track** para o satélite.
3. Configure a **Elevação fixa** para o ângulo real de montagem da antena. Essa é a elevação informada ao cliente. O software comanda o eixo de azimute. A tolerância padrão de azimute é 2°. Quando a elevação desejada difere da elevação fixa, o Gpredict pode repetir comandos. O Rotor agrupa as atualizações e só envia um novo movimento quando o azimute muda além da tolerância.

O primeiro cliente a comandar o rastreamento tem prioridade sobre outros clientes TCP e sobre apontamentos do N1MM+. Um comando manual do Rotor, **PARAR**, uma parada do N1MM+ ou uma falha prevalece. Use **Rearmar controle TCP** para retomar após uma suspensão. A perda do cliente ou seis segundos sem uma consulta ou comando do dono do rastreamento solicitam parada. Sessenta segundos sem novo alvo também encerram a sessão de movimento. [Protocolo rotctld e comandos compatíveis](PROTOCOLO.md#servidor-hamlib-rotctld)

Para uso em rede, escolha o IPv4 local da máquina do rotor ou `0.0.0.0` e permita no Firewall do Windows o tráfego **somente no perfil Privado** a partir do IP do aplicativo cliente. Use UDP para N1MM+/WSJT-X e TCP para rotctld. Esses protocolos operam sem autenticação. Mantenha as portas limitadas à rede local, sem redirecionamento no roteador.

## Velocidade máxima

No perfil **PU2PTU**, escolha **Velocidade máxima** na barra superior. O valor é confirmado pela resposta do Arduino. O mesmo limite vale para o controle manual no PC, os botões físicos e o apontamento automático.

| Nível | PWM máximo / 255 |
|---|---:|
| 1 | 70 |
| 2 | 90 |
| 3 | 110 |
| 4 | 140 |
| 5 | 175 |
| 6 | 220 |

Diminuir o limite durante movimento reduz imediatamente o PWM que estiver acima dele. Aumentá-lo libera uma subida gradual. O limite representa PWM, e não graus por segundo medidos: carga e alimentação influenciam a velocidade real.

O valor é salvo na EEPROM do Arduino e reaplicado após ligar. Ao conectar, o Windows consulta esse valor e não envia um ajuste antigo do PC. Uma alteração feita no display aparece também no Windows. A seleção fica indisponível enquanto o Arduino está em configuração local, controle físico ou falha. Se a confirmação de uma alteração não chegar, o aplicativo encerra a conexão e pede reconexão para conferir o valor real.

### Ajuste pelos dois botões do Arduino

1. Com o rotor já parado, mantenha **os dois botões pressionados por aproximadamente 2 s**.
2. Na tela de configuração, solte ambos antes de editar.
3. Pressione ESQ para diminuir ou DIR para aumentar; cada toque muda um nível, entre 1 e 6.
4. Pressione ambos para salvar e sair. Solte os dois antes de voltar a movimentar.

Pressionar ambos **durante movimento** para imediatamente. Continuar segurando nessa situação não abre o menu: é necessário soltar e iniciar uma nova pressão com o rotor já parado. Dentro do menu nenhum comando de movimento é aceito, e PARAR continua disponível sem fechar a configuração.

Um Uno com EEPROM sem uso começa no nível 6, igual ao máximo anterior. Se os registros de configuração estiverem inválidos, o firmware adota nível 1. A gravação usa dois registros alternados; salvar o mesmo nível não regrava a EEPROM. O guia do firmware detalha o procedimento de ensaio.

## Escala e cone no mapa

Use **+ / −** ou a roda do mouse para alterar o zoom até a visão global. Arraste o mapa para navegar ou use as teclas de seta com foco no mapa. **Centralizar estação** retorna à posição configurada e **Mostrar destino** enquadra a estação e o destino. A projeção Web Mercator aceita estação entre −85° e +85° de latitude.

O cone azul acompanha o azimute recebido da controladora. A linha central indica o eixo e a largura representa a abertura total configurada na estação. A opacidade vai de 5% a 60%. **Raio do cone** ajusta o comprimento visual em pixels. Na simulação, o cone segue a posição simulada.

Com um destino válido, a linha azul indica o **short path** pela geodésica WGS84. A linha vermelha indica o **long path** como o arco maior de um grande círculo. O percurso selecionado aparece em traço sólido, com destaque na legenda.

## Apontar por ângulo ou destino geográfico

Digite um ângulo de 0° a 360° e pressione **APONTAR** ou Enter no campo. Para grid:

1. Configure a estação.
2. Selecione **Grid**, digite um destino Maidenhead de até 8 caracteres e clique **Calcular** para ver o azimute e a distância.
3. Confira o resultado abaixo do mapa e clique **APONTAR PARA O DESTINO** na parte fixa da barra esquerda.

Para escolher um ponto no mapa, clique onde quer apontar e confira o azimute e a distância abaixo do mapa. Alterne entre **Rota curta (SP)** e **Rota longa (LP)** antes de confirmar pelo botão **APONTAR PARA O DESTINO** à esquerda. A mesma prévia atende grid, QRZ.com, prefixo/DXCC e WSJT-X. Um novo destino começa em SP. O cálculo de ângulo e distância funciona sem internet.

Abra **Registro de eventos** abaixo do mapa para consultar o histórico da sessão. Recolha o registro para liberar espaço no mapa.

Para configurar ou trocar a conta de busca, abra **Configurações → QRZ.com** e preencha usuário e senha. Clique **Testar conta** para verificar login e acesso à localização pela API XML antes de aplicar. Para trocar só a senha, mantenha o usuário preenchido e digite a nova senha. Para remover a conta, clique **Limpar conta** e aplique. As credenciais ficam em memória durante a execução.

Selecione **Indicativo**, digite o indicativo de destino e clique **Buscar no QRZ**. O QRZ.com pode exigir assinatura para retornar localização pela API. Quando a consulta devolver coordenadas ou grid, confira a estação no mapa e clique **APONTAR PARA O DESTINO**. [Documentação do QRZ.com](https://www.qrz.com/docs/xml/current_spec.html)

Selecione **DXCC** e digite um prefixo (por exemplo, `PY2`), parte do nome da entidade ou um código como `DXCC 108`. Use **Calcular** ou escolha o resultado na lista. Para uma consulta ambígua, como `3D2`, selecione a entidade antes de confirmar o apontamento. As coordenadas representam uma referência aproximada da entidade.

A base offline inclui **CTY.CSV** do projeto Amateur Radio Country Files, mantido por Jim Reisert, AD1C. Para atualizá-la, baixe o `cty.csv` na fonte, salve em `%APPDATA%\RotorPU2PTU\cty.csv` e reabra o programa. O aplicativo usa a base incluída quando o arquivo personalizado estiver ausente ou inválido. [Country Files](https://www.country-files.com/) · [Licença MIT da base](Windows/assets/LICENSE_CTY.txt)

Em **Configurações → Memórias**, edite o azimute e um nome de até sete caracteres para cada posição. Para memorizar a direção atual pelo painel, clique **Gravar posição atual** e escolha um dos seis botões. Em operação normal, clique em um botão preenchido para apontar para a memória correspondente.

ESQ/DIR giram enquanto pressionados. Soltar, retirar o mouse ou perder o foco solicita a parada. PARAR e Esc também solicitam a parada. As setas esquerda e direita comandam giro manual quando o foco está em um dos três botões de movimento. Na controladora PU2PTU, o firmware aplica limites, escolha do caminho mecânico, rampas e tempo máximo.

## Mapas, conexão e ícone

A porta pode reiniciar o Uno ao abrir. O aplicativo espera a identificação, solicita parada e lê o limite antes de habilitar movimento. Se a resposta inicial do limite faltar, consulta por até 2,5 s e pede reconexão se o prazo expirar. A perda de telemetria aparece no estado da conexão, com **Sem telemetria** no visor do azimute até restabelecer a comunicação.

Os mosaicos OpenStreetMap são carregados por duas threads independentes da comunicação serial. O cache local mantém imagens por pelo menos sete dias e revalida por HTTP. Somente a vista atual é solicitada, sem download antecipado de regiões. Sem rede, mosaicos disponíveis continuam aparecendo; áreas ausentes são sinalizadas. O controle USB continua funcionando. O cache não acompanha o pacote, e a atribuição permanece visível no mapa.

O instalador mantém o host `Python/Rotor_PU2PTU.exe`, ícone próprio nos atalhos e aplicação explícita dos ícones pequeno/grande ao título da janela. Erros de inicialização ficam em `%APPDATA%\RotorPU2PTU\startup.log`. A receita está em `Windows/Instalador/REBUILD.md`.

## Arquivos e validação

| Arquivo | Função |
|---|---|
| `Windows/rotor_pc.py` | Interface e comunicação |
| `Windows/rotor_i18n.py` | Traduções e bandeiras |
| `Windows/rotor_map.py` | Mapa, configuração e cache |
| `Windows/rotor_geo.py` | Grid, projeção e geodésicas |
| `Windows/rotor_gs232.py` | Perfis seriais e leitura de posição GS-232 |
| `Windows/rotor_serial_profiles.py` | Comandos e respostas dos perfis seriais de terceiros |
| `Windows/rotor_network.py` | Mensagens N1MM+ e WSJT-X e consulta QRZ.com |
| `Windows/rotor_rotctld.py` | Servidor TCP Hamlib |
| `Windows/rotor_pointing.py` e `Windows/rotor_dxcc.py` | Conversão mecânica e consulta offline DXCC |
| `Windows/rotor_windows.py` | Identidade e ícones nativos |
| `Arduino/rotor_1_2/rotor_1_2.ino` | Firmware completo desta versão |
| `Arduino/GUIA_FIRMWARE_1.2.md` | Ligações, operação local e ensaio |
| `VALIDACAO.md` | Resultados e limites dos testes |

A interface e o protocolo foram testados em Linux com Tk, simulação e portas seriais virtuais. O instalador Windows x64 foi verificado por inspeção do conteúdo. A instalação em Windows e o teste de bancada permanecem pendentes.

Dados de mapa: [OpenStreetMap contributors](https://www.openstreetmap.org/copyright). Avisos de terceiros: `Windows/Instalador/CREDITOS.txt`.
