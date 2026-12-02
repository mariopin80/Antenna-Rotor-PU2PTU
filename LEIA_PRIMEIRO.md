# Rotor PU2PTU — Windows 1.4.3 / Arduino 1.2

Autor: Mario Pin – PU2PTU

O botão **Configurações** dá acesso aos ajustes de estação, comunicação, QRZ.com, N1MM+, memórias e barra lateral. A última seção aberta é retomada ao voltar às configurações durante a mesma execução.

## Instalar ou atualizar

1. Feche o aplicativo aberto.
2. Para usar a controladora PU2PTU com **Arduino Uno**, verifique se o firmware é 1.2. O sketch completo está em `Arduino/rotor_1_2/rotor_1_2.ino` e o guia de gravação em `Arduino/GUIA_FIRMWARE_1.2.md`.
3. Execute **Rotor_PU2PTU_1.4.3_Setup_x64.exe** em Windows 10/11 x64. Use a mesma pasta para atualizar.
4. Abra pelo atalho **Rotor PU2PTU**. Para experimentar sem Arduino, use **Rotor PU2PTU - Simulacao** no menu Iniciar.
5. Abra **Configurações → Comunicação**. Selecione o protocolo, a porta serial e a taxa da controladora. Clique **Aplicar configurações** e depois **Conectar**. Feche o Monitor Serial da IDE antes de abrir uma conexão com o Uno.

O instalador inclui Python, Tcl/Tk e as bibliotecas. O perfil **PU2PTU** utiliza o firmware 1.2 com protocolo USB 2, identificação, telemetria e ajuste de PWM a **115200 baud**. Os perfis **GS-232A** e **GS-232B** sugerem **9600 baud** e usam a posição recebida para o azimute e o cone. Ajuste a taxa conforme a controladora. Os perfis GS-232 controlam azimute por comandos de grau inteiro.

A pasta inicial é `%LOCALAPPDATA%\Programs\RotorPU2PTU`, por usuário. As configurações anteriores são reutilizadas em `%APPDATA%\RotorPU2PTU`; o desinstalador preserva essa pasta. Não é necessário Python instalado para usar o instalador.

Para executar pelos fontes, instale Python 3.11/3.12 com Tcl/Tk e execute `Windows/INSTALAR.bat`, depois `Windows/INICIAR.bat` ou `Windows/SIMULAR.bat`.

## Painel de comandos e idiomas

A coluna esquerda começa com 390 px na escala padrão. Arraste a divisória para ajustar a largura entre cerca de 260 e 390 px, conforme a escala da tela. O azimute e os botões **ESQ**, **PARAR** e **DIR** ficam na parte fixa. A parte de baixo pode ser rolada. Enquanto você pressiona **ESQ** ou **DIR**, o botão correspondente fica verde.

Em **Configurações → Barra lateral**, escolha quais modos aparecem no painel. As opções são **Ângulo**, **Memórias**, **Grid**, **QRZ.com** e **Mapa**. Desmarcar um modo recolhe seus controles e libera espaço para os demais.

As pequenas bandeiras no canto inferior direito selecionam inglês (EUA), português (Brasil), espanhol (Espanha), alemão (Alemanha) e russo (Rússia). A troca é imediata e não apaga campos em edição. O idioma fica salvo entre execuções; os códigos do protocolo e os dados da estação independem dele.

## Configurar a estação e o feixe

Clique **Configurações → Estação** no alto do mapa. O formulário aparece na própria janela, no lugar do mapa, e contém:

- Nome ou indicativo da estação.
- Coordenadas WGS84 em graus decimais, com Sul e Oeste negativos. Digite os valores usando ponto ou vírgula ou use **Selecionar no mapa**. Um clique preenche as coordenadas no formulário.
- Grid Maidenhead de 2, 4, 6 ou 8 caracteres, como `GG66dr12`. O cálculo usa o centro da célula.
- **Abertura total do feixe −3 dB**, de 1° a 360°. Por exemplo, 60° corresponde a ±30° em relação ao centro.

**Aplicar configurações** salva e volta ao mapa. **Cancelar** descarta o rascunho. Se preferir voltar do seletor sem escolher um ponto, clique em **Voltar à configuração**. Abrir a configuração solicita parada e bloqueia comandos de movimento durante a edição.

O Norte fica para cima. A calibração do rotor deve usar Norte verdadeiro para coincidir com o mapa. Configurações da estação, mapa, conexão, N1MM+ e posições salvas ficam em `%APPDATA%\RotorPU2PTU\mapa.json`.

## Integração com N1MM Logger+

Em **Configurações → N1MM+**, marque **Receber comandos do N1MM+ neste PC**. A **Porta UDP** padrão é `12040`. No N1MM+, ajuste a saída **Rotor** em **Broadcast Data** para `127.0.0.1:12040`. Para usar outra porta, preencha o mesmo número nos dois programas. Se preencher o nome do rotor, use o mesmo valor que estiver em **Rotor Description** no N1MM+.

Na janela de entrada do logger, use **Alt+J** com um indicativo ou rumo, ou escolha **Turn Rotor** no menu de um spot. **Ctrl+Alt+J** envia parada. O Rotor PU2PTU recebe o rumo do logger e usa o perfil serial conectado. [Documentação do N1MM+](https://n1mmwp.hamdocs.com/setup/interfacing/)

A opção **Manter posição se o alvo já estiver no feixe** usa metade da abertura total de −3 dB em cada lado do azimute atual. Por exemplo, com 60° de abertura, um alvo a até 30° do rumo atual mantém a posição. A opção começa desmarcada.

## Velocidade máxima

No perfil **PU2PTU**, escolha **Velocidade máxima** na coluna esquerda. O valor só é considerado confirmado após a resposta do Arduino. O mesmo limite vale para controle manual no PC, botões físicos e automático.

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

Use **+ / −** ou a roda do mouse para alterar o zoom até a visão global. Arraste o mapa para navegar ou use as teclas de seta com foco no mapa. **Centralizar na estação** retorna à posição configurada e **Mostrar estação e destino** enquadra a rota. A projeção Web Mercator aceita estação entre −85° e +85° de latitude.

O cone azul acompanha o azimute recebido da controladora. A linha central indica o eixo e a largura representa a abertura total configurada na estação. A opacidade vai de 5% a 60%. **Raio do cone** ajusta o comprimento visual em pixels. Na simulação, o cone segue a posição simulada.

Com um destino válido, a linha azul indica o **short path** pela geodésica WGS84. A linha vermelha indica o **long path** como o arco maior de um grande círculo. A legenda fica no canto inferior direito do mapa.

## Apontar por ângulo, grid ou ponto no mapa

Digite um ângulo de 0° a 360° e pressione **APONTAR** ou Enter no campo. Para grid:

1. Configure a estação.
2. Digite um destino Maidenhead de até 8 caracteres e clique **Calcular** para ver o azimute e a distância.
3. Confira o resultado e clique **APONTAR PARA O GRID**.

Para escolher um ponto no mapa, clique onde quer apontar, confira o azimute e a distância e use **APONTAR PARA O DESTINO**. O apontamento pelo mapa usa o rumo do short path. O cálculo de ângulo e distância também funciona sem internet.

Para configurar ou trocar a conta de busca, abra **Configurações → QRZ.com** e preencha usuário e senha. Clique **Testar conta** para verificar login e acesso à localização pela API XML antes de aplicar. Para trocar só a senha, mantenha o usuário preenchido e digite a nova senha. Para remover a conta, clique **Limpar conta** e aplique. As credenciais ficam em memória durante a execução.

Digite um indicativo em **Destino por indicativo** e clique **Buscar no QRZ**. O QRZ.com pode exigir assinatura para retornar localização pela API. Quando a consulta devolver coordenadas ou grid, confira a estação no mapa e clique **APONTAR PARA O DESTINO**. [Documentação do QRZ.com](https://www.qrz.com/docs/xml/current_spec.html)

Em **Configurações → Memórias**, edite o azimute e um nome de até sete caracteres para cada posição. Para memorizar a direção atual pelo painel, clique **Gravar posição atual** e escolha um dos seis botões. Em operação normal, clique em um botão preenchido para apontar para a memória correspondente.

ESQ/DIR giram enquanto pressionados. Soltar, retirar o mouse ou perder o foco solicita a parada. PARAR e Esc também solicitam a parada. As setas esquerda e direita comandam giro manual quando o foco está em um dos três botões de movimento. Na controladora PU2PTU, o firmware aplica limites, escolha do caminho mecânico, rampas e tempo máximo.

## Mapas, conexão e ícone

A porta pode reiniciar o Uno ao abrir. O aplicativo espera a identificação, solicita parada e lê o limite antes de habilitar movimento. Se a resposta inicial do limite faltar, consulta por até 2,5 s e pede reconexão se o prazo expirar. A perda de telemetria aparece como **Estado desconhecido** até restabelecer a comunicação.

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
| `Windows/rotor_network.py` | Mensagens N1MM+ e consulta QRZ.com |
| `Windows/rotor_windows.py` | Identidade e ícones nativos |
| `Arduino/rotor_1_2/rotor_1_2.ino` | Firmware completo desta versão |
| `Arduino/GUIA_FIRMWARE_1.2.md` | Ligações, operação local e ensaio |
| `VALIDACAO.md` | Resultados e limites dos testes |

A interface e o protocolo foram testados em Linux com Tk, simulação e portas seriais virtuais. O instalador Windows x64 foi verificado por inspeção do conteúdo. A instalação em Windows e o teste de bancada permanecem pendentes.

Dados de mapa: [OpenStreetMap contributors](https://www.openstreetmap.org/copyright). Avisos de terceiros: `Windows/Instalador/CREDITOS.txt`.
