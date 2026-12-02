# Protocolo USB 2 — Rotor PU2PTU / firmware 1.2

115200 baud, 8 bits, sem paridade, 1 stop bit, sem controle de fluxo. Texto ASCII com LF (`\n`); CR anterior é ignorado. Até 39 caracteres por linha. Números usam ponto decimal.

## Comandos

| Linha | Ação / resposta |
|---|---|
| `HELLO` | `ROTOR,2,1.2`, seguido de `SPEED,n` |
| `PING` | Renova contato do computador, sem resposta ou movimento |
| `STOP` | Cancela movimento e desliga PWM; `OK,STOP`. Não fecha o menu local e não libera sensor ainda inválido |
| `JOG,L` / `JOG,R` | Manual USB; renovar antes de 550 ms |
| `MOVE,135.5` | Automático; `OK,MOVE`; manter contato via PING |
| `SPEED?` | Consulta o nível salvo; responde `SPEED,n` |
| `SPEED,n` | Salva nível inteiro 1–6, confirma `OK,SPEED` e `SPEED,n`; não inicia movimento |

`n` deve ser exatamente um dígito de 1 a 6, sem espaços, casas decimais ou zeros à esquerda. Níveis e PWM máximos: 1=70, 2=90, 3=110, 4=140, 5=175, 6=220. O teto é aplicado no Arduino a todos os modos. Reduzi-lo corta imediatamente o excesso de PWM; elevar permite subida gradual.

Apenas JOG/MOVE válidos e PING renovam o contato remoto. HELLO, consultas, alterações de velocidade e comandos inválidos não prolongam movimento remoto. Não há IDs de transação nem checksum no transporte USB local; JOG e PING não têm confirmação individual.

Erros: `ERR,ANGLE`, `ERR,SPEED`, `ERR,LOCAL`, `ERR,FAULT`, `ERR,CONFIG`, `ERR,COMMAND`, `ERR,LINE`. No menu local, JOG, MOVE e escrita SPEED são rejeitados com CONFIG; SPEED? e STOP continuam disponíveis. Botões físicos têm prioridade sobre movimento remoto.

Linhas longas, caracteres de controle ou fragmentos incompletos por mais de 250 ms são descartados até o próximo LF.

Ao iniciar, o Uno envia `BOOT,1.2`, `ROTOR,2,1.2` e o nível. Uma resposta HELLO repetida é normal; BOOT após conexão estabelecida significa reinício e exige nova conexão. No perfil PU2PTU, o aplicativo Windows valida a identidade `ROTOR,2,1.2` e lê SPEED antes de habilitar comandos.

## Telemetria

STAT continua com os mesmos nove campos, cerca de 10 vezes por segundo:

```text
STAT,120.0,120.0,34.1,0,0,0,NA,0,0
```

| Campo após STAT | Significado |
|---|---|
| 1 | Azimute filtrado em graus, 0–360 |
| 2 | Posição mecânica contínua em graus |
| 3 | Posição na barra em %, esquerda=0, direita=100 |
| 4 | Modo: 0 parado; 1 local; 2 JOG USB; 3 automático USB; 4 falha; **5 configuração local** |
| 5 | Motor: −1 esquerda; 0 parado; +1 direita |
| 6 | PWM aplicado; nunca supera o teto do nível salvo |
| 7 | Alvo mecânico do automático, ou NA |
| 8 | Fim de curso: −1 baixa tensão/direito; 0 normal; +1 alta tensão/esquerdo |
| 9 | Motivo: 0 operador; 1 alvo; 2 limite; 3 link; 4 sensor; 5 travamento; 6 tempo; 7 local; 8 dois botões; **9 configuração local** |

Uma linha independente `SPEED,n` é enviada aproximadamente a cada segundo e ao alterar o nível/consultar. Ela evita mudar a estrutura STAT e sincroniza alterações feitas pelos botões.

Alvos podem usar a pequena sobreposição mecânica. Use posição mecânica para distância física e azimute para indicação cardinal. O prazo de contato remoto expira em 1.000 ms; PING posterior não retoma um comando cancelado. O ajuste de velocidade não altera o destino nem remove os limites de curso.


## Perfis seriais de terceiros

Os perfis usam 8 bits, sem paridade, um stop bit e sem controle de fluxo. Ajuste a taxa à configurada na controladora. O curso nominal do aplicativo é 0–360° para GS-232, DCU-1 e EasyComm II. O perfil SPID admite −180° a 540° mecânicos. Cada controladora continua responsável pelos próprios limites de hardware.

| Perfil | Baud padrão | Posição / apontar / parar | Controle manual contínuo |
| --- | ---: | --- | --- |
| GS-232A / B | 9600 | `C` / `M135` / `S`, terminados em CR. Posição `+0135` (A) ou `AZ=135` (B). | `L` ou `R`. |
| DCU-1 | 4800 | `AP1135;AM1;` e parada `AS1;` nos aparelhos que a implementam. Mostra posição indisponível. | Use o painel da controladora. |
| DCU-1 (AI1) | 4800 | `AI1;` → `;135`, `AP1135;AM1;` para apontar e `;` para parar. Variante acompanhada pelo RC1-H e pelo Rotor-EZ. | Use o painel da controladora. |
| EasyComm II | 9600 | `AZ` → `AZ135.0`, `AZ135.0` para apontar e `SA` para parar. Fim de linha LF. Exige controladora com comandos independentes de azimute. | `ML` ou `MR`. |
| SPID Rot1Prog | 1200 | Consulta e parada com quadros binários de 13 bytes, função `0x1F` ou `0x0F`. Posição em resposta de 5 bytes, três dígitos numéricos com offset de 360. Apontamento função `0x2F`. | Use o painel da controladora. |

O DCU-1 original permite apontamento local sem telemetria. Se a parada serial não for implementada no aparelho, use a parada física. Park, comando de giro do N1MM+ e rastreamento TCP dependem de telemetria. DCU-1 (AI1) é para equipamentos que documentem retorno `;ddd` e parada por `;`. Uma controladora ERC pode exigir `AS1;`.

As respostas fora do formato ou do curso são descartadas. Sem uma primeira resposta válida em 3 s, a conexão não libera o controle. A perda de telemetria após a conexão solicita parada e encerra o link. O perfil SPID acima usa o modo Rot1Prog de azimute.

[Manual Hy-Gain DCU-1/X](https://www.radiomanual.info/schemi/ACC_rotator/Hy-gain_DCU-1_X_user.pdf) · [Manual Hy-Gain RC1-H](https://www.radiomanual.info/schemi/ACC_rotator/Hy-gain_RC1-H_user.pdf) · [EasyComm II](https://github.com/Hamlib/Hamlib/blob/Hamlib-4.7/rotators/easycomm/easycomm.c) · [SPID Rot1Prog](https://github.com/Hamlib/Hamlib/blob/Hamlib-4.7/rotators/spid/spid.c)

## Servidor Hamlib rotctld

Cada comando TCP ASCII termina em LF e admite CR antes do LF. `P`, `S` e `K` respondem `RPRT 0` quando aceitos. `p` responde com o azimute medido ou simulado e a elevação fixa, um valor por linha. A opção `+` usa a resposta estendida com o nome do comando, campos identificados e `RPRT`. Separadores como `|` e `;` retornam todos os registros numa linha.

| Comando | Operação |
| --- | --- |
| `P AZ EL` / `\set_pos AZ EL` | Aceita o alvo de azimute para rastreamento. O valor de elevação recebido é validado e o eixo de azimute recebe o comando. |
| `p` / `\get_pos` | Retorna azimute atual verdadeiro (0°–360°) e a elevação fixa configurada. |
| `S` / `\stop` | Para. Uma sessão TCP ativa só pode ser comandada por seu dono. |
| `K` / `\park` | Move para a posição Park configurada se a controladora estiver pronta. |
| `1` / `\dump_caps` | Informa capacidades, eixo disponível, ângulos e elevação fixa. |
| `q` / `\quit` | Fecha a sessão. |

`RPRT -1` indica argumento inválido, `-4` operação indisponível, `-9` arbitragem e `-11` falta de posição ou conexão pronta. O servidor permite consultas de mais de um cliente e um único dono do movimento. O desenho dos feixes e a posição informada aos clientes usam o mesmo offset de estação. [Manual Hamlib rotctld](https://hamlib.sourceforge.net/html/rotctld.1.html) · [Cliente de antena do Gpredict](https://github.com/csete/gpredict/blob/master/src/gtk-rot-ctrl.c)
