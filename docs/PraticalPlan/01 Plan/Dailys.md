13/Oct - 10:50/11:17
Guilherme - Começar Pipeline
Paulo/Ale - Começar a trabalhar com o drone/ESP
Paulo - Pesquisa mais a funda dos UARTS
Bruno - Continua Gesture Recognition Program
Ler Safety Rules
Overview das Safety Rules
Perguntas sobre "Cage" e Hélices
Bruno Flight Pilot decidido

14/Oct - 11:58/12:11
Guilherme - Progresso nas issues/PR
Paulo - Possibilidade de live sync no obsidian
Prep Weekly(14/Oct)
- Como correu a semana + proxima semana
- Falar das docs
- Falar do CI/CD
- Bruno esta a trabalhar com o Gesture Capture e ROS2
- Paulo e Ale testar ESP(WIFI)
- Thiago soldar modulo antena(ELRS)
Ale - Perguntar como esta o progresso da equipa na weekly

16/Oct - 15:58/16:12
Falar sobre a apresentaçao da sprint
Falar de weeklys, o que contar com ela
Mesma idea para a weekly do que foi combinado no dia 14/Oct
Como funciona as weeklys, sprints, retrospective.
Paulo - Continua a trabalhar com o ESP e vai avançar com o backup do firmware e do FC.
Bruno - Trabalhar com o ROS2, gestures e nodes
Tiago - Soldar e perceção de hardware mais a fundo. Vai investigar conexão entre o comando e o drone.
Guilherme - Melhorias docs e ajuda com os outros elementos.


19/Oct - 09:36/09:50
Ale saiu do grupo.
Perceber como vai proceder relativamente ao grupo agora com 4 pessoas.
Falar com a Maria relativamente a este situação.
Planeamento da sprint
	Mostrar a board do github
	Documentação
Paulo - Estudar hardware e progredir com os testes no drone.
Thiago - Avançar com a documentação do FPV e testes relacionados com ele
Bruno - Avanço nos nodes e talvez radio
Guilherme - Verificar motores, acrescentar CI/CD pipelines.

20/Oct - 09:06/09:30
Planeamento de sprint Overview
	Tiago vai verificar o Gazebo
	Bruno vai entrar no Gazebo tambem, continuar a trabalhar nos fail safes
	Guilherme CI/CD e ajudar malta, melhorar o readme.
Paulo - Juntar o grupo em pares, Guilherme e Bruno trabalhar nos nodes e Paulo e Thiago trabalhar diretamente no drone.
Guilherme - Atrasar o HIL para a próxima sprint.
Guilherme - Estudar mais um pouco a AI, avançar com multi-agent.
Objetivos da semana
Paulo - Investigar diff de latencias
Bruno - Mais sinais.

21/Oct - 12:26/12:34
Problemas com a bateria no dia anterior. Ficamos sem uma bateria.(As duas equipas ficaram sem uma bateria - Total 2 baterias, 1 para cada equipa)
Problemas com comando/bateria.
Atualização possivel de firmware.
Weekly hoje - Paulo vai
Bruno - Continuar a ROS/Nodes - Containers
Paulo - Continuação dos testes de latência.
Guilherme - Ajudar os outros elementos.
Tiago - Investigação dos parametros. Gazebo.

22/Oct - 09:46/09:50
Thiago - Gazebo e ajudar Paulo na ligacao entre o ESP e o FC
Paulo - Continuar a trabalhar no ESP e tentar melhorar a performance do ESP.
Bruno - Continuar node-flight
Guilherme - HIL runner, e preparar a proxima sprint
**Blockers**
Tiago - Radio

23/Oct - 10:52/10:58
Paulo - Vai continuar testar conexoes/benchmark
Thiago - Recalibrar motores e Gazebo
Bruno - confirmar mission node conexecao com os outros nodes, implementar failsafes nos nodes.
Guilherme - Ler documentacao
**Blockers**
Paulo - Verificar os testes por causa de problemas de cabos no dia anterior.

26/Oct - 15:47:15:56
Bruno - Update ao gestures para processamentos de mais gestoe + scalability para os dois braços
Guilherme - HIL a funcionar, com a funcionar
Paulo - Sprint 07 -  UDP e TCP ao mesmo tempo, em principio está a funcionar, problemas relacionados com cabos, a realizar os testes de momento.
Tiago - Gazebo operacional e comunicação com ele operacional. Comunicação com o firmware.(tentativa).
**Blockers**
Bruno - Falta de confiança nos gestures, testar mais a fundo com eles.

28/Oct - 10:55:11:00
Bruno - Continuar a trabalhar nos nodes e melhorar los.
Paulo - Ajudar Tiago relativamente as latencias do drone e comunicaçao com os parametros do drone.
Tiago - Paramentros de safety do drone para fazer o drone voar em principio hoje
Guilherme - Trabalhar diretamente com o drone(hélices, bateria, etc etc)
A equipa quer colocar o drone no primeiro voo hoje.
**Blockers**
Tiago - FC e latencias( Ajuda do Paulo hoje)

29/Oct - 12:37/12:46
Tiago - Considerações da weekly e obter telemetria da blackbox.
Guilherme - Preparação da retroespective.
Bruno - Preparar parte da apresentação da retrospective relativamente aos nodes.
Paulo - Ajudar o Tiago com o drone.

02/Nov - 10:17/10:22
Guilherme - A sprint correu bem, foi uma sprint bem. Hoje - Passar pelas issues
Tiago - Foco num sensor de laser (possivelmente)
Paulo - Ver as issues assigned a ele
Bruno - Ver issues assigned a ele, foco no flight interface.

03/Nov 11:02/11:05
Guilherme - Hil
Bruno - Implementar protocolo relativamente a issue, trabalho bloqueado por decisions
Paulo - Baseado nas decisoes vai trabalhar num protocolo de comunicação entre drone e ground station
**Blockers**
Paulo - Decisoes a ser tomadas apos daily
Bruno - Decisoes a serem tomadas apos daily

04/Nov 09:27/09:32
Guilherme - Continuar a trabalhar no protocolo C++
Paulo - Continuar a trabalhar no protocolo
Tiago - Continuar a issue #100
Bruno - Trabalhar no rosbag com live do drone e trabalhar no flight interface.
**Blockers**
Possivelmente arranjar um range finder(Proxima sprint)
Estudar bem o que está incluido no código de sprint.
Issues relacionados com o Paulo

05/Nov - 09:55/10:03
Tiago - Ver o PR #138 e verificar issues associadas a elas e trabalhar nelas
Paulo - Documentação sobre PR de ontem
Bruno - PR reviews e ler documentação.
Guilherme - Acrescentar blockers nas issues, ajudar nas issues associadas ao Paulo.
**Blockers**
Bruno - Esperar que alguem livre para telemetria do drone live. Esperar por PR's

12/Nov - 10:23/10:26
Bruno - Trabalhar nos nodes
Guilherme - Trabalhar no HIL, e apoiar o Paulo no protocolo de comunicação (C++)
Tiago - Protocolo de comunicação(Python), ThoneFlow, estudos para possivelmente de um outro sensor e testes
Paulo - Desenvolver o protocolo de comunicação(C++), testes no ground até ao ESP (Python), investigar problema que causou red no HIL
**Blocker**
Bruno - Esperar por team decisions
Paulo - Esperar pela reparação do drone
Guilherme - Esperar pela decisão do Paulo sobre o HIL

13/Nov - 11:15/11:20
Guilherme - Tratar da apresentação da retro e tentar fechar o issue do HIL
Bruno - Terminar issue 103 + terminar issue 86
Tiago - Terminar o issue 107
Paulo - Perceber o problema do HIL relativamente ao firmware. Tentar terminar issues pendentes. 
Verificar a issue (Sprint 2 demo).
**Blockers**
Tiago - FC
Paulo - HiL

16/Nov - 10:32/10:34
Guilherme - Avancar com os testes de HiL
Bruno - Lifecycle node pronto a ser entregue e implementar flight interface nas sims
Tiago - Terminar a issue do ThoneFlow e tentar tratar do USB
Paulo - Continuar com issues pendentes da semana passada. Avancar com a issue 171
**Blockers**
Geral - USB

19/Nov - 11:04/11:09
Bruno - Acabar o issue #186, arch documento. 
Guilherme - A perceber o problema com o HIL e corregir. Arch documento
Paulo - Avançar com issues onde não existe blockers
Tiago - Terminou teste sensor ThoneFlow, avanço no Gazebo. Tentar perceber cage
**Blocker**
Paulo - Drone
Tiago - Drone
Guilherme - Esperar por runs no Hil e pelo o Bruno terminar o seu issue.

24/Nov - 11:33/11:35
Guilherme - Melhorar os docs, fazer o registo do novo sensor que chegou ontem que via trocar o ThoneFlow
Paulo - Estudar e treinar para o piloto
Tiago - Teste do sensor novo, buscar o drone
Bruno - Issue #129 e treinar pilotagem
**Blockers**
Paulo e Guilherme - Drone

02/Dez - 10:11/10:15
Guilherme - Ajudar nas issues em geral
Bruno - Ajudar nas issues em geral, e acabar os gestures
Paulo - Teste para fazer no drone e ajudar nas issues
Tiago - Ativar o SD no comando, fazer testes de failsafes, e fazer testes do MTF.
**Blockers**
Paulo - Drone

14/Dez - 10:00/12:20
Definir o use caso do projecto para o Module 02, exemplos no seame.02
Falar sobre o use case, o que podemos fazer com o que temos, outras ideas.
Discutir ideas para uses cases
- Segurança de propriedade privada
- Segurança de praias
- Manutenção das casas
- Segurança de rodovias interiores
- Manutenção de rodovias(auto-estradas)
Decisão de equipa: Manutenção das auto-estradas
Verificação das auto-estradas
---

## Glossary

| Term       | Meaning                                                                                |
| ---------- | -------------------------------------------------------------------------------------- |
| **Daily**  | The short stand-up where each person says what they did and what blocks them.          |
| **Weekly** | The weekly team meeting with progress, docs and CI/CD status.                          |
| **CI/CD**  | Continuous Integration and Delivery: automated build, test and release pipeline.       |
| **ESP**    | The ESP8266 WiFi microcontroller used as the drone communication module.               |
| **UART**   | Universal Asynchronous Receiver/Transmitter: an asynchronous serial interface.         |
| **ELRS**   | ExpressLRS, the open source radio-control link used on our receiver.                   |
| **ROS 2**  | The second-generation Robot Operating System middleware used for robotics integration. |
| **PR**     | Pull Request: a proposed change submitted for review before merging.                   |
