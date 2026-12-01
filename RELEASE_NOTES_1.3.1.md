## Instalação

Baixe **Rotor_PU2PTU_1.3.1_Setup_x64.exe** para Windows 10/11 x64. O instalador inclui Python, Tcl/Tk e as bibliotecas. Para atualizar, feche o aplicativo e use a mesma pasta de instalação.

O aplicativo é compatível com **firmware Arduino 1.2 e protocolo serial 2**. Quem já usa a 1.3.0 com esse firmware pode instalar a 1.3.1 e reconectar. Para conhecer a interface sem o rotor, abra o atalho **Rotor PU2PTU - Simulacao**.

## Mudanças

- Barra lateral redimensionável. Azimute e comandos manuais fixos, com **ESQ** ou **DIR** em verde enquanto acionado.
- Configuração da estação com seleção pelo mapa, validação do método escolhido e botões de confirmação e cancelamento lado a lado.
- Mapa com arraste, setas quando em foco, zoom global, seleção de destino e atalhos para enquadrar a estação e a rota.
- Cone de orientação independente do zoom, trajeto WGS84 até o destino e indicação de disponibilidade dos mosaicos.
- Apontamento a partir da prévia do grid ou ponto selecionado, com campo de ângulo independente.
- Indicação de estado desconhecido na perda de telemetria e nova consulta com prazo para ler a velocidade ao conectar.

## Validação e integridade

40 testes Python e 25 cenários de firmware aprovados. O instalador foi extraído e o conteúdo foi conferido contra os fontes. A instalação nativa no Windows e o ensaio no rotor físico permanecem pendentes.

**Tamanho** 16.198.631 bytes

**SHA-256** `6869f26d181d233602e5e8be63ee3d347bc871ed9cfa896d90f52fa34abf8e69`
