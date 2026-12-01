## Instalação

Baixe **Rotor_PU2PTU_1.4.0_Setup_x64.exe** para Windows 10/11 x64. O instalador inclui Python, Tcl/Tk e as bibliotecas. Para atualizar, feche o aplicativo e use a mesma pasta de instalação.

Abra **Configurar estação → Conexão**, selecione o protocolo, a porta e a taxa, aplique as configurações e clique **Conectar**. O perfil PU2PTU usa o **firmware Arduino 1.2**, com protocolo USB 2 a 115200 baud. O atalho **Rotor PU2PTU - Simulacao** permite experimentar a interface sem uma controladora.

## Mudanças

- Perfis seriais **PU2PTU**, **GS-232A** e **GS-232B** para controle de azimute. A lateral mostra a situação da conexão, o protocolo, a porta e a taxa.
- **N1MM+** no mesmo computador, com apontamento por indicativo, rumo ou spot e comando de parada. A opção de manter a posição quando o alvo já estiver no feixe começa desmarcada.
- **Seis posições salvas** e grids Maidenhead de até **oito caracteres** para estação e destino.
- Busca de indicativos no **QRZ.com**, com prévia no mapa antes de comandar o giro. O serviço pode exigir assinatura para retornar a localização pela API.
- **Short path** e **long path** em cores distintas, com legenda e ajuste do raio do cone independente da opacidade. Os botões **Cancelar** e **Aplicar configurações** ficam à esquerda.

## Validação e integridade

47 testes Python e 25 cenários do firmware aprovados. Os perfis GS-232 e o N1MM+ foram exercitados com portas virtuais e datagramas. A consulta ao QRZ.com foi testada com respostas simuladas. O instalador passou por extração e 34 verificações estáticas. A instalação no Windows e os ensaios em controladoras físicas permanecem pendentes.

**Tamanho** 16.203.476 bytes

**SHA-256** `d1bf514913bb36872ed677e4e74f5ade0b366e31bfaaecb74dfbcfb067486358`
