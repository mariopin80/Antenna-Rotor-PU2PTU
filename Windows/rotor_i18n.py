"""Textos da interface. Chaves e dados persistidos independem do idioma."""
import re
from PIL import Image, ImageDraw

LANGUAGES = {"en": "English", "pt": "Português", "es": "Español",
             "de": "Deutsch", "ru": "Русский"}
ORDER = ("pt", "en", "es", "de", "ru")
# Cada entrada contém português, inglês, espanhol, alemão e russo.
TEXT = {
 "subtitle": ("Controle de azimute", "Azimuth control", "Control de azimut", "Azimutsteuerung", "Управление азимутом"),
 "refresh": ("Atualizar portas", "Refresh ports", "Actualizar puertos", "Ports aktualisieren", "Обновить порты"),
 "connect": ("Conectar", "Connect", "Conectar", "Verbinden", "Подключить"),
 "disconnect": ("Desconectar", "Disconnect", "Desconectar", "Trennen", "Отключить"),
 "disconnected": ("Desconectado", "Disconnected", "Desconectado", "Getrennt", "Отключено"),
 "connecting": ("Conectando…", "Connecting…", "Conectando…", "Verbindung wird hergestellt…", "Подключение…"),
 "connected": ("Conectado · {protocol}\n{port} · {baud} baud", "Connected · {protocol}\n{port} · {baud} baud", "Conectado · {protocol}\n{port} · {baud} baud", "Verbunden · {protocol}\n{port} · {baud} Baud", "Подключено · {protocol}\n{port} · {baud} бод"),
 "current_azimuth": ("AZIMUTE ATUAL", "CURRENT AZIMUTH", "AZIMUT ACTUAL", "AKTUELLER AZIMUT", "ТЕКУЩИЙ АЗИМУТ"),
 "waiting_rotor": ("AGUARDANDO ROTOR", "WAITING FOR ROTOR", "ESPERANDO ROTOR", "WARTE AUF ROTOR", "ОЖИДАНИЕ РОТОРА"),
 "no_telemetry": ("SEM TELEMETRIA", "NO TELEMETRY", "SIN TELEMETRÍA", "KEINE TELEMETRIE", "НЕТ ТЕЛЕМЕТРИИ"),
 "unknown_motion": ("Estado desconhecido", "State unknown", "Estado desconocido", "Zustand unbekannt", "Состояние неизвестно"),
 "left_limit": ("Limite esquerdo", "Left limit", "Límite izquierdo", "Linker Anschlag", "Левый предел"),
 "right_limit": ("Limite direito", "Right limit", "Límite derecho", "Rechter Anschlag", "Правый предел"),
 "left": ("ESQ", "LEFT", "IZQ", "LINKS", "ВЛЕВО"),
 "stop": ("PARAR", "STOP", "PARAR", "STOPP", "СТОП"),
 "right": ("DIR", "RIGHT", "DER", "RECHTS", "ВПРАВО"),
 "hold_hint": ("Segure para girar · Esc: parar", "Hold to turn · Esc: stop", "Mantenga para girar · Esc: parar", "Halten: drehen · Esc: Stopp", "Удерживать: поворот · Esc: стоп"),
 "max_speed": ("Velocidade máxima", "Maximum speed", "Velocidad máxima", "Höchstgeschwindigkeit", "Максимальная скорость"),
 "speed_value": ("Nível {level} / 6", "Level {level} / 6", "Nivel {level} / 6", "Stufe {level} / 6", "Уровень {level} / 6"),
 "speed_wait": ("Aguardando limite do Arduino", "Waiting for Arduino limit", "Esperando límite del Arduino", "Warte auf Arduino-Limit", "Ожидание лимита Arduino"),
 "speed_saving": ("Salvando no Arduino…", "Saving to Arduino…", "Guardando en Arduino…", "Speichern auf Arduino…", "Сохранение в Arduino…"),
 "speed_saved": ("Limite salvo: nível {level}/6.", "Limit saved: level {level}/6.", "Límite guardado: nivel {level}/6.", "Limit gespeichert: Stufe {level}/6.", "Лимит сохранён: уровень {level}/6."),
 "speed_timeout": ("O Arduino não confirmou o limite. Reconecte para conferir.", "Arduino did not confirm the limit. Reconnect to check.", "Arduino no confirmó el límite. Reconecte para verificar.", "Arduino hat das Limit nicht bestätigt. Zur Prüfung neu verbinden.", "Arduino не подтвердил лимит. Подключитесь заново для проверки."),
 "target_label": ("Novo ângulo (0° a 360°)", "New angle (0° to 360°)", "Nuevo ángulo (0° a 360°)", "Neuer Winkel (0° bis 360°)", "Новый угол (0°–360°)"),
 "active_target": ("Alvo {target:.1f}° · faltam {remaining:.1f}°", "Target {target:.1f}° · {remaining:.1f}° left", "Destino {target:.1f}° · faltan {remaining:.1f}°", "Ziel {target:.1f}° · noch {remaining:.1f}°", "Цель {target:.1f}° · осталось {remaining:.1f}°"),
 "point": ("APONTAR", "POINT", "APUNTAR", "ANFAHREN", "НАВЕСТИ"),
 "grid_label": ("Destino por grid (até 8 caracteres)", "Target grid (up to 8 characters)", "Grid destino (hasta 8 caracteres)", "Ziel-Locator (bis zu 8 Zeichen)", "Локатор цели (до 8 знаков)"),
 "calculate": ("Calcular", "Calculate", "Calcular", "Berechnen", "Расчёт"),
 "clear": ("Limpar", "Clear", "Borrar", "Löschen", "Сброс"),
 "point_grid": ("APONTAR PARA O GRID", "POINT TO GRID", "APUNTAR AL GRID", "LOCATOR ANFAHREN", "НАВЕСТИ НА ЛОКАТОР"),
 "point_map": ("APONTAR PARA O DESTINO", "POINT TO TARGET", "APUNTAR AL DESTINO", "ZIEL ANFAHREN", "НАВЕСТИ НА ЦЕЛЬ"),
 "map_point": ("Ponto no mapa", "Map point", "Punto en el mapa", "Kartenpunkt", "Точка на карте"),
 "point_result": ("{lat:.5f}, {lon:.5f}\n{azimuth:.1f}° · {distance:.1f} km", "{lat:.5f}, {lon:.5f}\n{azimuth:.1f}° · {distance:.1f} km", "{lat:.5f}, {lon:.5f}\n{azimuth:.1f}° · {distance:.1f} km", "{lat:.5f}, {lon:.5f}\n{azimuth:.1f}° · {distance:.1f} km", "{lat:.5f}, {lon:.5f}\n{azimuth:.1f}° · {distance:.1f} км"),
 "grid_prompt": ("Calcule um grid ou clique no mapa.", "Calculate a grid or click the map.", "Calcule un grid o pulse en el mapa.", "Locator berechnen oder Karte anklicken.", "Рассчитайте локатор или нажмите на карту."),
 "grid_only_prompt": ("Calcule o destino pelo grid.", "Calculate the target from its grid.", "Calcule el destino a partir de su locator.", "Ziel aus dem Locator berechnen.", "Рассчитайте цель по локатору."),
 "map_only_prompt": ("Clique no mapa para escolher o destino.", "Click the map to choose a target.", "Pulse en el mapa para elegir un destino.", "Karte anklicken, um ein Ziel zu wählen.", "Нажмите на карту, чтобы выбрать цель."),
 "grid_initial": ("Configure a estação e calcule o destino.", "Set the station and calculate the target.", "Configure la estación y calcule el destino.", "Station einstellen und Ziel berechnen.", "Настройте станцию и рассчитайте цель."),
 "grid_result": ("{grid} (centro)\n{azimuth:.1f}° · {distance:.1f} km", "{grid} (centre)\n{azimuth:.1f}° · {distance:.1f} km", "{grid} (centro)\n{azimuth:.1f}° · {distance:.1f} km", "{grid} (Mitte)\n{azimuth:.1f}° · {distance:.1f} km", "{grid} (центр)\n{azimuth:.1f}° · {distance:.1f} км"),
 "simulation": ("SIMULAÇÃO", "SIMULATION", "SIMULACIÓN", "SIMULATION", "СИМУЛЯЦИЯ"),
 "simulation_hint": ("SIMULAÇÃO · sem motor conectado", "SIMULATION · no motor connected", "SIMULACIÓN · sin motor conectado", "SIMULATION · kein Motor angeschlossen", "СИМУЛЯЦИЯ · мотор не подключён"),
 "select_port": ("Escolha a porta COM em Configurações → Comunicação.", "Select a COM port in Settings → Communication.", "Elija el puerto COM en Configuración → Comunicación.", "Wählen Sie den COM-Port unter Einstellungen → Kommunikation.", "Выберите COM-порт в разделе Настройки → Связь."),
 "verifying": ("Confirmando firmware e posição.", "Checking firmware and position.", "Verificando firmware y posición.", "Firmware und Position werden geprüft.", "Проверка прошивки и положения."),
 "connection_established": ("Conexão estabelecida; comandos habilitados.", "Connected; controls enabled.", "Conexión establecida; controles habilitados.", "Verbunden; Steuerung freigegeben.", "Соединение установлено; управление доступно."),
 "identified": ("Firmware {version} identificado.", "Firmware {version} identified.", "Firmware {version} identificado.", "Firmware {version} erkannt.", "Обнаружена прошивка {version}."),
 "stop_requested": ("Parada solicitada.", "Stop requested.", "Parada solicitada.", "Stopp angefordert.", "Запрошена остановка."),
 "move_requested": ("Apontamento solicitado: {angle:g}°.", "Pointing requested: {angle:g}°.", "Apuntamiento solicitado: {angle:g}°.", "Ziel angefordert: {angle:g}°.", "Запрошено наведение: {angle:g}°."),
 "telemetry_expired": ("Telemetria expirou; parada solicitada.", "Telemetry expired; stop requested.", "Telemetría vencida; parada solicitada.", "Telemetrie abgelaufen; Stopp angefordert.", "Телеметрия просрочена; запрошена остановка."),
 "connection_error": ("Erro de conexão", "Connection error", "Error de conexión", "Verbindungsfehler", "Ошибка подключения"),
 "connection_closed": ("Conexão encerrada", "Connection closed", "Conexión cerrada", "Verbindung beendet", "Соединение закрыто"),
 "mode_0": ("Parado", "Stopped", "Parado", "Gestoppt", "Остановлен"),
 "mode_1": ("Botões físicos", "Local buttons", "Botones físicos", "Lokale Tasten", "Кнопки контроллера"),
 "mode_2": ("Manual pelo computador", "Manual from computer", "Manual desde el PC", "Manuell am PC", "Ручное управление с ПК"),
 "mode_3": ("Apontamento automático", "Automatic pointing", "Apuntamiento automático", "Automatische Positionierung", "Автоматическое наведение"),
 "mode_4": ("Falha · corrija e pressione PARAR", "Fault · correct and press STOP", "Fallo · corrija y pulse PARAR", "Fehler · beheben und STOPP drücken", "Ошибка · устраните и нажмите СТОП"),
 "mode_5": ("Configurando no Arduino", "Arduino settings open", "Configurando en Arduino", "Einstellung am Arduino", "Настройка на Arduino"),
 "reason_0": ("Parada pelo operador", "Stopped by operator", "Parada del operador", "Vom Bediener gestoppt", "Остановлен оператором"),
 "reason_1": ("Alvo atingido", "Target reached", "Destino alcanzado", "Ziel erreicht", "Цель достигнута"),
 "reason_2": ("Limite de curso", "Travel limit", "Límite de recorrido", "Endanschlag", "Предел хода"),
 "reason_3": ("Comunicação interrompida", "Communication lost", "Comunicación interrumpida", "Kommunikation unterbrochen", "Связь потеряна"),
 "reason_4": ("Leitura do sensor inválida", "Invalid sensor reading", "Lectura de sensor no válida", "Ungültiger Sensorwert", "Недопустимое показание датчика"),
 "reason_5": ("Sem mudança de posição por 8 s", "No position change for 8 s", "Sin cambio de posición por 8 s", "Seit 8 s keine Positionsänderung", "Положение не меняется 8 с"),
 "reason_6": ("Tempo de movimento excedido", "Movement timeout", "Tiempo de movimiento excedido", "Bewegungszeit überschritten", "Превышено время движения"),
 "reason_7": ("Controle pelos botões físicos", "Controlled by local buttons", "Control mediante botones físicos", "Steuerung über lokale Tasten", "Управление кнопками контроллера"),
 "reason_8": ("Dois botões físicos pressionados", "Both local buttons pressed", "Ambos botones físicos pulsados", "Beide lokalen Tasten gedrückt", "Нажаты обе кнопки контроллера"),
 "reason_9": ("Ajuste de velocidade no Arduino", "Speed adjustment on Arduino", "Ajuste de velocidad en Arduino", "Geschwindigkeit am Arduino einstellen", "Настройка скорости на Arduino"),
 "err_LOCAL": ("Solte os botões físicos para usar o PC.", "Release the local buttons to use the PC.", "Suelte los botones físicos para usar el PC.", "Lokale Tasten loslassen, um den PC zu nutzen.", "Отпустите кнопки контроллера для управления с ПК."),
 "err_FAULT": ("Corrija a falha e pressione PARAR.", "Correct the fault and press STOP.", "Corrija el fallo y pulse PARAR.", "Fehler beheben und STOPP drücken.", "Устраните ошибку и нажмите СТОП."),
 "err_ANGLE": ("Informe um ângulo de 0° a 360°.", "Enter an angle from 0° to 360°.", "Introduzca un ángulo de 0° a 360°.", "Winkel von 0° bis 360° eingeben.", "Введите угол от 0° до 360°."),
 "err_SPEED": ("Escolha um nível de velocidade de 1 a 6.", "Choose a speed level from 1 to 6.", "Elija un nivel de velocidad de 1 a 6.", "Geschwindigkeitsstufe von 1 bis 6 wählen.", "Выберите уровень скорости от 1 до 6."),
 "err_CONFIG": ("Conclua a configuração pelos botões do Arduino.", "Finish settings using the Arduino buttons.", "Termine la configuración con los botones del Arduino.", "Einstellung mit den Arduino-Tasten abschließen.", "Завершите настройку кнопками Arduino."),
 "err_COMMAND": ("Comando não reconhecido pelo firmware.", "Command not recognised by firmware.", "Comando no reconocido por el firmware.", "Firmware erkennt den Befehl nicht.", "Прошивка не распознала команду."),
 "err_LINE": ("Uma linha serial inválida foi descartada.", "An invalid serial line was discarded.", "Se descartó una línea serie no válida.", "Ungültige serielle Zeile verworfen.", "Отброшена недопустимая строка последовательного порта."),
 "course_available": ("Curso disponível", "Travel available", "Recorrido disponible", "Freier Stellbereich", "Ход доступен"),
 "detail": ("{detail}\n{limit} · PWM {pwm}/255", "{detail}\n{limit} · PWM {pwm}/255", "{detail}\n{limit} · PWM {pwm}/255", "{detail}\n{limit} · PWM {pwm}/255", "{detail}\n{limit} · ШИМ {pwm}/255"),
 "settings_save_error": ("Não foi possível salvar as configurações.", "Could not save settings.", "No se pudo guardar la configuración.", "Einstellungen konnten nicht gespeichert werden.", "Не удалось сохранить настройки."),
 "map_title": ("MAPA DE APONTAMENTO", "POINTING MAP", "MAPA DE APUNTAMIENTO", "RICHTUNGSKARTE", "КАРТА НАВЕДЕНИЯ"),
 "station_settings": ("Configurações", "Settings", "Configuración", "Einstellungen", "Настройки"),
 "station_title": ("CONFIGURAÇÕES", "SETTINGS", "CONFIGURACIÓN", "EINSTELLUNGEN", "НАСТРОЙКИ"),
 "station_name": ("Nome / indicativo", "Name / callsign", "Nombre / indicativo", "Name / Rufzeichen", "Имя / позывной"),
 "coords_mode": ("Coordenadas WGS84 em graus decimais", "WGS84 coordinates in decimal degrees", "Coordenadas WGS84 en grados decimales", "WGS84-Koordinaten in Dezimalgrad", "Координаты WGS84 в десятичных градусах"),
 "grid_mode": ("Grid locator (centro da célula)", "Grid locator (cell centre)", "Grid locator (centro de celda)", "Maidenhead-Locator (Zellenmitte)", "Локатор Maidenhead (центр ячейки)"),
 "latitude": ("Latitude (Sul negativo)", "Latitude (south negative)", "Latitud (sur negativo)", "Breitengrad (Süd negativ)", "Широта (юг — отрицательная)"),
 "longitude": ("Longitude (Oeste negativo)", "Longitude (west negative)", "Longitud (oeste negativo)", "Längengrad (West negativ)", "Долгота (запад — отрицательная)"),
 "station_grid": ("Grid de até 8 caracteres, como GG66dr12", "Grid up to 8 characters, e.g. GG66dr12", "Grid de hasta 8 caracteres, p. ej. GG66dr12", "Locator mit bis zu 8 Zeichen, z. B. GG66dr12", "Локатор до 8 знаков, например GG66dr12"),
 "latitude_hint": ("O mapa aceita latitudes entre −85° e +85°.", "The map supports latitudes from −85° to +85°.", "El mapa admite latitudes entre −85° y +85°.", "Die Karte unterstützt Breitengrade von −85° bis +85°.", "Карта поддерживает широты от −85° до +85°."),
 "beam_label": ("Abertura total do feixe −3 dB (°)", "Total −3 dB beamwidth (°)", "Apertura total del haz −3 dB (°)", "Gesamte −3-dB-Strahlbreite (°)", "Полная ширина луча −3 дБ (°)"),
 "beam_hint": ("Exemplo: 60° corresponde a 30° para cada lado do centro.", "Example: 60° means 30° on each side of the centre.", "Ejemplo: 60° son 30° a cada lado del centro.", "Beispiel: 60° bedeutet 30° auf jeder Seite der Mitte.", "Пример: 60° — это по 30° с каждой стороны оси."),
 "apply_station": ("Aplicar configurações", "Apply settings", "Aplicar configuración", "Einstellungen übernehmen", "Применить настройки"),
 "cancel": ("Cancelar", "Cancel", "Cancelar", "Abbrechen", "Отмена"),
 "select_on_map": ("Selecionar no mapa", "Select on map", "Seleccionar en el mapa", "Auf der Karte auswählen", "Выбрать на карте"),
 "station_pick_title": ("LOCALIZAÇÃO DA ESTAÇÃO", "STATION LOCATION", "UBICACIÓN DE LA ESTACIÓN", "STATIONSSTANDORT", "МЕСТОПОЛОЖЕНИЕ СТАНЦИИ"),
 "station_pick_hint": ("Arraste para navegar. Clique no ponto da estação para preencher as coordenadas.", "Drag to navigate. Click the station location to fill in its coordinates.", "Arrastre para navegar. Pulse en la estación para completar sus coordenadas.", "Zum Navigieren ziehen. Stationsstandort anklicken, um die Koordinaten einzutragen.", "Перетащите карту для навигации. Нажмите на место станции, чтобы заполнить координаты."),
 "back_config": ("Voltar à configuração", "Back to settings", "Volver a la configuración", "Zurück zu Einstellungen", "Назад к настройкам"),
 "station_prompt": ("Configure a estação para calcular o azimute de apontamento.", "Set the station to calculate pointing azimuth.", "Configure la estación para calcular el azimut de apuntamiento.", "Station einstellen, um den Zielazimut zu berechnen.", "Настройте станцию для расчёта азимута наведения."),
 "center_station": ("Centralizar na estação", "Centre on station", "Centrar en la estación", "Station zentrieren", "Центр на станции"),
 "fit_target": ("Mostrar estação e destino", "Show station and target", "Mostrar estación y destino", "Station und Ziel zeigen", "Показать станцию и цель"),
 "opacity": ("Opacidade: {value:.0f}%", "Opacity: {value:.0f}%", "Opacidad: {value:.0f}%", "Deckkraft: {value:.0f}%", "Непрозрачность: {value:.0f}%"),
 "map_heading": ("Antena: {angle:.1f}°", "Antenna: {angle:.1f}°", "Antena: {angle:.1f}°", "Antenne: {angle:.1f}°", "Антенна: {angle:.1f}°"),
 "cone_hidden": ("Aguardando telemetria · cone oculto", "Waiting for telemetry · beam hidden", "Esperando telemetría · haz oculto", "Warte auf Telemetrie · Strahl ausgeblendet", "Ожидание телеметрии · луч скрыт"),
 "map_state": ("{heading} · feixe −3 dB {opening:g}°", "{heading} · −3 dB beam {opening:g}°", "{heading} · haz −3 dB {opening:g}°", "{heading} · −3-dB-Strahl {opening:g}°", "{heading} · луч −3 дБ {opening:g}°"),
 "loading_map": ("Carregando mapa…", "Loading map…", "Cargando mapa…", "Karte wird geladen…", "Загрузка карты…"),
 "map_partial": ("Mapa parcial em cache", "Partial cached map", "Mapa parcial en caché", "Teilkarte aus dem Cache", "Карта частично загружена из кэша"),
 "map_base_unavailable": ("Mapa base indisponível", "Basemap unavailable", "Mapa base no disponible", "Grundkarte nicht verfügbar", "Подложка карты недоступна"),
 "map_target": ("Destino {grid} · {bearing:.1f}° · {distance:.1f} km", "Target {grid} · {bearing:.1f}° · {distance:.1f} km", "Destino {grid} · {bearing:.1f}° · {distance:.1f} km", "Ziel {grid} · {bearing:.1f}° · {distance:.1f} km", "Цель {grid} · {bearing:.1f}° · {distance:.1f} км"),
 "invalid_grid": ("Grid inválido. Use 2, 4, 6 ou 8 caracteres, como GG66dr12.", "Invalid grid. Use 2, 4, 6 or 8 characters, e.g. GG66dr12.", "Grid no válido. Use 2, 4, 6 u 8 caracteres, p. ej. GG66dr12.", "Ungültiger Locator. 2, 4, 6 oder 8 Zeichen verwenden, z. B. GG66dr12.", "Недопустимый локатор. Используйте 2, 4, 6 или 8 знаков, например GG66dr12."),
 "same_destination": ("O destino coincide com a estação. Escolha outro ponto.", "The target matches the station. Choose a different point.", "El destino coincide con la estación. Elija otro punto.", "Das Ziel entspricht der Station. Einen anderen Punkt wählen.", "Цель совпадает со станцией. Выберите другую точку."),
 "invalid_number": ("{field}: informe um número de {low} a {high}.", "{field}: enter a number from {low} to {high}.", "{field}: introduzca un número de {low} a {high}.", "{field}: Zahl von {low} bis {high} eingeben.", "{field}: введите число от {low} до {high}."),
 "serial_missing": ("pySerial ausente. Execute INSTALAR.bat.", "pySerial is missing. Run INSTALAR.bat.", "Falta pySerial. Ejecute INSTALAR.bat.", "pySerial fehlt. INSTALAR.bat ausführen.", "Нет pySerial. Запустите INSTALAR.bat."),
 "serial_partial": ("Escrita serial incompleta.", "Incomplete serial write.", "Escritura serie incompleta.", "Unvollständige serielle Übertragung.", "Неполная запись в последовательный порт."),
 "firmware_timeout": ("O rotor não respondeu com firmware 1.2. Confira a COM e grave o novo .ino.", "Rotor did not respond with firmware 1.2. Check the COM port and upload the new .ino.", "El rotor no respondió con firmware 1.2. Revise el puerto COM y cargue el nuevo .ino.", "Rotor antwortet nicht mit Firmware 1.2. COM-Port prüfen und neue .ino-Datei übertragen.", "Ротор не ответил прошивкой 1.2. Проверьте COM-порт и загрузите новый файл .ino."),
 "telemetry_missing": ("Sem telemetria. Confira o USB e a alimentação.", "No telemetry. Check USB and power.", "Sin telemetría. Revise USB y alimentación.", "Keine Telemetrie. USB und Stromversorgung prüfen.", "Нет телеметрии. Проверьте USB и питание."),
 "board_reset": ("Arduino reiniciou durante a conexão. Conecte novamente.", "Arduino restarted during the connection. Reconnect.", "Arduino se reinició durante la conexión. Reconecte.", "Arduino wurde während der Verbindung neu gestartet. Neu verbinden.", "Arduino перезапустился во время соединения. Подключитесь заново."),
 "firmware_incompatible": ("Firmware incompatível. Grave o firmware 1.2 deste pacote.", "Incompatible firmware. Upload firmware 1.2 from this package.", "Firmware incompatible. Cargue el firmware 1.2 de este paquete.", "Inkompatible Firmware. Firmware 1.2 aus diesem Paket übertragen.", "Несовместимая прошивка. Загрузите прошивку 1.2 из этого пакета."),
 "station_tab": ("Estação", "Station", "Estación", "Station", "Станция"),
 "connection_tab": ("Comunicação", "Communication", "Comunicación", "Kommunikation", "Связь"),
 "qrz_tab": ("QRZ.com", "QRZ.com", "QRZ.com", "QRZ.com", "QRZ.com"),
 "n1mm_tab": ("N1MM+", "N1MM+", "N1MM+", "N1MM+", "N1MM+"),
 "presets_tab": ("Memórias", "Presets", "Memorias", "Speicherplätze", "Память"),
 "sidebar_tab": ("Barra lateral", "Sidebar", "Barra lateral", "Seitenleiste", "Боковая панель"),
 "pointing_modes": ("Modos de apontamento visíveis", "Visible pointing modes", "Modos de orientación visibles", "Sichtbare Ausrichtungsarten", "Видимые способы наведения"),
 "pointing_angle": ("Ângulo", "Angle", "Ángulo", "Winkel", "Угол"),
 "pointing_grid": ("Grid", "Grid", "Locator", "Locator", "Локатор"),
 "pointing_map": ("Mapa", "Map", "Mapa", "Karte", "Карта"),
 "protocol": ("Protocolo", "Protocol", "Protocolo", "Protokoll", "Протокол"),
 "port_label": ("Porta serial", "Serial port", "Puerto serie", "Serieller Port", "Последовательный порт"),
 "baud_rate": ("Taxa de comunicação (baud)", "Baud rate", "Velocidad (baudios)", "Baudrate", "Скорость (бод)"),
 "port_unavailable": ("{port} indisponível. Escolha a porta em Configurações → Comunicação.", "{port} unavailable. Select a port in Settings → Communication.", "{port} no disponible. Elija un puerto en Configuración → Comunicación.", "{port} nicht verfügbar. Wählen Sie einen Port unter Einstellungen → Kommunikation.", "{port} недоступен. Выберите порт в разделе Настройки → Связь."),
 "gs_verifying": ("Aguardando azimute da controladora.", "Waiting for controller azimuth.", "Esperando el azimut del controlador.", "Warte auf den Azimut der Steuerung.", "Ожидание азимута контроллера."),
 "gs_no_position": ("Sem resposta de azimute. Confira a porta, o protocolo e a taxa.", "No azimuth response. Check the port, protocol and baud rate.", "Sin respuesta de azimut. Revise el puerto, el protocolo y la velocidad.", "Keine Azimutantwort. Port, Protokoll und Baudrate prüfen.", "Нет ответа об азимуте. Проверьте порт, протокол и скорость."),
 "gs_position": ("Posição recebida · {angle}°", "Position received · {angle}°", "Posición recibida · {angle}°", "Position empfangen · {angle}°", "Положение получено · {angle}°"),
 "cone_radius": ("Raio do cone · {value:.0f} px", "Cone radius · {value:.0f} px", "Radio del cono · {value:.0f} px", "Kegelradius · {value:.0f} px", "Радиус сектора · {value:.0f} пкс"),
 "n1mm_enable": ("Receber comandos do N1MM+", "Receive N1MM+ commands", "Recibir comandos de N1MM+", "N1MM+-Befehle empfangen", "Принимать команды N1MM+"),
 "n1mm_beam": ("Manter posição se o alvo já estiver no feixe", "Hold position if the target is in the beam", "Mantener la posición si el destino está en el haz", "Position halten, wenn das Ziel im Strahl liegt", "Сохранить положение, если цель в луче"),
 "n1mm_name": ("Nome do rotor no N1MM+ (opcional)", "N1MM+ rotor name (optional)", "Nombre del rotor en N1MM+ (opcional)", "Rotorname in N1MM+ (optional)", "Имя ротора в N1MM+ (необязательно)"),
 "n1mm_port": ("Porta UDP", "UDP port", "Puerto UDP", "UDP-Port", "Порт UDP"),
 "n1mm_invalid_port": ("Informe uma porta inteira de 1 a 65535.", "Enter an integer port from 1 to 65535.", "Introduzca un puerto entero de 1 a 65535.", "Geben Sie einen Port von 1 bis 65535 als ganze Zahl ein.", "Введите целый номер порта от 1 до 65535."),
 "n1mm_inside": ("Alvo dentro do feixe · {angle:g}°", "Target in the beam · {angle:g}°", "Destino dentro del haz · {angle:g}°", "Ziel im Strahl · {angle:g}°", "Цель в луче · {angle:g}°"),
 "presets": ("Posições salvas", "Saved positions", "Posiciones guardadas", "Gespeicherte Positionen", "Сохранённые позиции"),
 "preset_angle": ("Azimute (°)", "Azimuth (°)", "Azimut (°)", "Azimut (°)", "Азимут (°)"),
 "preset_name": ("Nome (até 7 caracteres)", "Name (up to 7 characters)", "Nombre (hasta 7 caracteres)", "Name (bis zu 7 Zeichen)", "Имя (до 7 символов)"),
 "preset_invalid_angle": ("Memória {slot}. Informe um azimute de 0° a 360°.", "Preset {slot}. Enter an azimuth from 0° to 360°.", "Memoria {slot}. Introduzca un azimut de 0° a 360°.", "Speicherplatz {slot}. Geben Sie einen Azimut von 0° bis 360° ein.", "Ячейка {slot}. Введите азимут от 0° до 360°."),
 "preset_invalid_name": ("Memória {slot}. Use um nome de até 7 caracteres.", "Preset {slot}. Use a name up to 7 characters long.", "Memoria {slot}. Use un nombre de hasta 7 caracteres.", "Speicherplatz {slot}. Verwenden Sie einen Namen mit bis zu 7 Zeichen.", "Ячейка {slot}. Используйте имя длиной до 7 символов."),
 "preset_save": ("Gravar posição atual", "Save current position", "Guardar posición actual", "Aktuelle Position speichern", "Сохранить текущее положение"),
 "preset_choose": ("Escolha uma memória", "Choose a preset slot", "Elija una memoria", "Speicherplatz wählen", "Выберите ячейку"),
 "preset_saved": ("Posição {slot} gravada · {angle:.1f}°", "Position {slot} saved · {angle:.1f}°", "Posición {slot} guardada · {angle:.1f}°", "Position {slot} gespeichert · {angle:.1f}°", "Позиция {slot} сохранена · {angle:.1f}°"),
 "callsign_label": ("Destino por indicativo", "Target callsign", "Indicativo de destino", "Zielrufzeichen", "Позывной цели"),
 "qrz_search": ("Buscar no QRZ", "Search QRZ", "Buscar en QRZ", "In QRZ suchen", "Поиск в QRZ"),
 "qrz_user": ("Usuário do QRZ.com", "QRZ.com username", "Usuario de QRZ.com", "QRZ.com-Benutzername", "Имя пользователя QRZ.com"),
 "qrz_password": ("Senha do QRZ.com", "QRZ.com password", "Contraseña de QRZ.com", "QRZ.com-Passwort", "Пароль QRZ.com"),
 "qrz_test": ("Testar conta", "Test account", "Probar cuenta", "Konto testen", "Проверить аккаунт"),
 "qrz_testing": ("Testando conta no QRZ.com…", "Testing QRZ.com account…", "Probando la cuenta de QRZ.com…", "QRZ.com-Konto wird getestet…", "Проверка аккаунта QRZ.com…"),
 "qrz_test_ok": ("Conta pronta para apontamento.", "Account ready for pointing.", "Cuenta lista para orientar la antena.", "Konto für die Ausrichtung bereit.", "Аккаунт готов для наведения."),
 "qrz_test_limited": ("Login aceito. Acesso XML limitado pela assinatura.", "Login accepted. XML access limited by subscription.", "Inicio de sesión aceptado. Acceso XML limitado por la suscripción.", "Anmeldung erfolgreich. Der XML-Zugriff ist durch das Abonnement eingeschränkt.", "Вход выполнен. Доступ к XML ограничен подпиской."),
 "qrz_clear": ("Limpar conta", "Clear account", "Borrar cuenta", "Konto entfernen", "Очистить данные аккаунта"),
 "qrz_clear_pending": ("A conta será removida ao aplicar.", "Apply the settings to remove the account.", "Aplique la configuración para borrar la cuenta.", "Übernehmen Sie die Einstellungen, um das Konto zu entfernen.", "Примените настройки, чтобы удалить данные аккаунта."),
 "qrz_configured": ("Conta configurada até fechar o aplicativo. Digite outra senha para trocar.", "Account configured until the app closes. Enter a new password to change it.", "Cuenta configurada hasta cerrar la aplicación. Escriba otra contraseña para cambiarla.", "Konto bis zum Schließen der Anwendung eingerichtet. Geben Sie zum Ändern ein neues Passwort ein.", "Аккаунт настроен до закрытия приложения. Для смены введите новый пароль."),
 "qrz_not_configured": ("Informe usuário e senha e aplique as configurações.", "Enter your username and password and apply the settings.", "Introduzca usuario y contraseña y aplique la configuración.", "Geben Sie Benutzername und Passwort ein und übernehmen Sie die Einstellungen.", "Введите имя пользователя и пароль, затем примените настройки."),
 "qrz_need_both": ("Informe usuário e senha para configurar a conta.", "Enter a username and password to set up the account.", "Introduzca usuario y contraseña para configurar la cuenta.", "Geben Sie Benutzername und Passwort ein, um das Konto einzurichten.", "Для настройки аккаунта укажите имя пользователя и пароль."),
 "qrz_loading": ("Buscando no QRZ.com…", "Searching QRZ.com…", "Buscando en QRZ.com…", "Suche in QRZ.com…", "Поиск в QRZ.com…"),
 "qrz_invalid_call": ("Informe um indicativo válido.", "Enter a valid callsign.", "Introduzca un indicativo válido.", "Gültiges Rufzeichen eingeben.", "Введите допустимый позывной."),
 "qrz_auth": ("Confira o usuário e a senha do QRZ.com.", "Check your QRZ.com username and password.", "Revise el usuario y la contraseña de QRZ.com.", "QRZ.com-Benutzername und Passwort prüfen.", "Проверьте имя пользователя и пароль QRZ.com."),
 "qrz_subscription": ("A API XML do QRZ.com exige assinatura para fornecer a localização.", "The QRZ.com XML API requires a subscription to provide the location.", "La API XML de QRZ.com requiere una suscripción para proporcionar la ubicación.", "Die XML-API von QRZ.com benötigt ein Abonnement für den Standort.", "Для получения местоположения через XML нужна подписка QRZ.com."),
 "qrz_not_found": ("Indicativo não encontrado no QRZ.com.", "Callsign not found on QRZ.com.", "Indicativo no encontrado en QRZ.com.", "Rufzeichen in QRZ.com nicht gefunden.", "Позывной не найден в QRZ.com."),
 "qrz_no_location": ("A consulta não retornou coordenadas nem grid válidos.", "No valid coordinates or locator in the result.", "La consulta no devolvió coordenadas ni un grid válidos.", "Keine gültigen Koordinaten oder Locator im Ergebnis.", "Нет допустимых координат или локатора."),
 "qrz_unavailable": ("Consulta ao QRZ.com indisponível. Tente novamente.", "QRZ.com lookup unavailable. Try again.", "La búsqueda en QRZ.com no está disponible. Inténtelo de nuevo.", "Abfrage bei QRZ.com nicht verfügbar. Erneut versuchen.", "Поиск в QRZ.com недоступен. Повторите попытку."),
 "qrz_timeout": ("O QRZ.com demorou a responder. Tente novamente.", "QRZ.com took too long to respond. Try again.", "QRZ.com tardó en responder. Inténtelo de nuevo.", "QRZ.com hat nicht rechtzeitig geantwortet. Erneut versuchen.", "QRZ.com не ответил вовремя. Повторите попытку."),
 "qrz_connection": ("Falha de conexão com o serviço XML do QRZ.com.", "Connection to the QRZ.com XML service failed.", "Falló la conexión con el servicio XML de QRZ.com.", "Verbindung zum XML-Dienst von QRZ.com fehlgeschlagen.", "Ошибка подключения к службе XML QRZ.com."),
 "qrz_certificate": ("Falha na validação do certificado HTTPS do QRZ.com.", "QRZ.com HTTPS certificate validation failed.", "Falló la validación del certificado HTTPS de QRZ.com.", "Das HTTPS-Zertifikat von QRZ.com konnte nicht validiert werden.", "Не удалось проверить сертификат HTTPS QRZ.com."),
 "qrz_tls_setup": ("Validação de certificados do Windows indisponível. Confira a instalação do Rotor.", "Windows certificate validation unavailable. Check the Rotor installation.", "Validación de certificados de Windows no disponible. Compruebe la instalación de Rotor.", "Windows-Zertifikatsprüfung nicht verfügbar. Prüfen Sie die Rotor-Installation.", "Проверка сертификатов Windows недоступна. Проверьте установку Rotor."),
 "qrz_http_forbidden": ("O QRZ.com recusou a consulta XML (HTTP 403).", "QRZ.com denied the XML request (HTTP 403).", "QRZ.com rechazó la consulta XML (HTTP 403).", "QRZ.com hat die XML-Anfrage abgelehnt (HTTP 403).", "QRZ.com отклонил XML-запрос (HTTP 403)."),
 "qrz_response": ("O serviço XML do QRZ.com retornou uma resposta inesperada.", "The QRZ.com XML service returned an unexpected response.", "El servicio XML de QRZ.com devolvió una respuesta inesperada.", "Der XML-Dienst von QRZ.com hat eine unerwartete Antwort geliefert.", "Служба XML QRZ.com вернула неожиданный ответ."),
 "short_path": ("Rota curta (SP)", "Short path (SP)", "Ruta corta (SP)", "Kurzer Pfad (SP)", "Короткий путь (SP)"),
 "long_path": ("Rota longa (LP)", "Long path (LP)", "Ruta larga (LP)", "Langer Pfad (LP)", "Длинный путь (LP)"),
 "path_toggle": ("{path} · Alternar", "{path} · Switch", "{path} · Cambiar", "{path} · Wechseln", "{path} · Сменить"),
 "antipodal_target": ("Destino no antípoda. Escolha outro ponto.", "Destination is antipodal. Choose another point.", "El destino es antípoda. Elija otro punto.", "Ziel liegt auf dem Antipoden. Anderen Punkt wählen.", "Цель находится на антиподе. Выберите другую точку."),
 "dxcc_tab": ("Prefixo / DXCC", "Prefix / DXCC", "Prefijo / DXCC", "Präfix / DXCC", "Префикс / DXCC"),
 "dxcc_query": ("Prefixo ou entidade DXCC", "Prefix or DXCC entity", "Prefijo o entidad DXCC", "Präfix oder DXCC-Gebiet", "Префикс или территория DXCC"),
 "dxcc_ambiguous": ("Selecione uma entidade na lista.", "Select an entity from the list.", "Seleccione una entidad de la lista.", "Ein Gebiet aus der Liste auswählen.", "Выберите территорию из списка."),
 "dxcc_unknown": ("Prefixo ou entidade desconhecido.", "Unknown prefix or entity.", "Prefijo o entidad desconocida.", "Unbekanntes Präfix oder Gebiet.", "Неизвестный префикс или территория."),
 "dxcc_approximate": ("Localização aproximada da entidade", "Approximate entity location", "Ubicación aproximada de la entidad", "Ungefähre Position des Gebiets", "Приблизительное положение территории"),
 "dxcc_unavailable": ("Base DXCC indisponível.", "DXCC dataset unavailable.", "Base DXCC no disponible.", "DXCC-Datenbank nicht verfügbar.", "База DXCC недоступна."),
 "park": ("Estacionar (Park)", "Park", "Estacionar (Park)", "Parken", "Парковка"),
 "park_azimuth": ("Azimute de estacionamento (°) · vazio para desativar", "Park azimuth (°) · blank to disable", "Azimut de estacionamiento (°) · vacío para desactivar", "Parkazimut (°) · leer zum Deaktivieren", "Азимут парковки (°) · пусто для отключения"),
 "invalid_park": ("Informe um azimute de estacionamento de 0° a 360°.", "Enter a park azimuth from 0° to 360°.", "Introduzca un azimut de estacionamiento de 0° a 360°.", "Parkazimut von 0° bis 360° eingeben.", "Укажите азимут парковки от 0° до 360°."),
 "invalid_offset": ("Informe um offset de −180° a +180°.", "Enter an offset from −180° to +180°.", "Introduzca un offset de −180° a +180°.", "Offset von −180° bis +180° eingeben.", "Укажите смещение от −180° до +180°."),
 "antenna_offset": ("Offset de azimute (°) · soma à leitura do rotor", "Azimuth offset (°) · added to rotor reading", "Offset de azimut (°) · se suma a la lectura", "Azimut-Offset (°) · wird zum Rotorwinkel addiert", "Смещение азимута (°) · прибавляется к показанию"),
 "bidirectional": ("Antena bidirecional", "Bidirectional antenna", "Antena bidireccional", "Bidirektionale Antenne", "Двунаправленная антенна"),
 "unreachable_angle": ("Azimute fora do curso da controladora.", "Azimuth outside controller travel.", "Azimut fuera del recorrido del controlador.", "Azimut außerhalb des Rotorbereichs.", "Азимут за пределами хода контроллера."),
 "position_unavailable": ("POSIÇÃO INDISPONÍVEL", "POSITION UNAVAILABLE", "POSICIÓN NO DISPONIBLE", "POSITION NICHT VERFÜGBAR", "ПОЗИЦИЯ НЕДОСТУПНА"),
 "dcu_one_way": ("DCU-1 original: se PARAR não responder, use o botão físico.", "Original DCU-1: use the physical stop if STOP has no effect.", "DCU-1 original: si PARAR no responde, use el botón físico.", "Originaler DCU-1: Bei Bedarf am Gerät stoppen.", "Оригинальный DCU-1: при необходимости остановите на устройстве."),
 "network_host": ("IPv4 local", "Local IPv4 address", "IPv4 local", "Lokale IPv4-Adresse", "Локальный IPv4-адрес"),
 "network_host_hint": ("127.0.0.1 para este PC · 0.0.0.0 para todas as interfaces", "127.0.0.1 for this PC · 0.0.0.0 for all interfaces", "127.0.0.1 para este PC · 0.0.0.0 para todas las interfaces", "127.0.0.1 für diesen PC · 0.0.0.0 für alle Schnittstellen", "127.0.0.1 для этого ПК · 0.0.0.0 для всех интерфейсов"),
 "network_tcp_port": ("Porta TCP", "TCP port", "Puerto TCP", "TCP-Port", "Порт TCP"),
 "invalid_ipv4": ("Informe um endereço IPv4 válido.", "Enter a valid IPv4 address.", "Introduzca una dirección IPv4 válida.", "Gültige IPv4-Adresse eingeben.", "Укажите действительный IPv4-адрес."),
 "feedback_host": ("IPv4 para enviar posição (UDP 13010) · opcional", "Position feedback IPv4 (UDP 13010) · optional", "IPv4 de destino de posición (UDP 13010) · opcional", "IPv4 für Positionsrückmeldung (UDP 13010) · optional", "IPv4 для отправки позиции (UDP 13010) · необязательно"),
 "listener_active": ("Em escuta {host}:{port}", "Listening on {host}:{port}", "Escuchando en {host}:{port}", "Empfang auf {host}:{port}", "Ожидание на {host}:{port}"),
 "listener_unavailable": ("Falha ao abrir a porta {port} na interface selecionada.", "Could not open port {port} on the selected interface.", "No se pudo abrir el puerto {port} en la interfaz seleccionada.", "Port {port} ließ sich auf der Schnittstelle nicht öffnen.", "Не удалось открыть порт {port} на выбранном интерфейсе."),
 "wsjtx_tab": ("WSJT-X", "WSJT-X", "WSJT-X", "WSJT-X", "WSJT-X"),
 "wsjtx_enable": ("Receber destino do WSJT-X", "Receive WSJT-X target", "Recibir destino de WSJT-X", "WSJT-X-Ziel empfangen", "Получать цель WSJT-X"),
 "wsjtx_preview": ("Prévia do destino WSJT-X", "Preview WSJT-X target", "Vista previa del destino WSJT-X", "WSJT-X-Ziel anzeigen", "Просмотреть цель WSJT-X"),
 "wsjtx_grid_missing": ("Sem grid DX", "No DX grid", "Sin locator DX", "Kein DX-Locator", "Нет DX-локатора"),
 "wsjtx_no_target": ("Sem destino selecionado", "No target selected", "Sin destino seleccionado", "Kein Ziel ausgewählt", "Цель не выбрана"),
 "rotctld_tab": ("Hamlib / Gpredict", "Hamlib / Gpredict", "Hamlib / Gpredict", "Hamlib / Gpredict", "Hamlib / Gpredict"),
 "rotctld_enable": ("Ativar servidor rotctld", "Enable rotctld server", "Activar servidor rotctld", "rotctld-Server aktivieren", "Включить сервер rotctld"),
 "fixed_elevation": ("Elevação fixa informada ao cliente (°)", "Fixed elevation reported to client (°)", "Elevación fija reportada al cliente (°)", "An Client gemeldete feste Elevation (°)", "Фиксированный угол места для клиента (°)"),
 "tracking_tolerance": ("Tolerância do rastreamento em azimute (°)", "Azimuth tracking tolerance (°)", "Tolerancia de seguimiento en azimut (°)", "Nachführtoleranz im Azimut (°)", "Допуск слежения по азимуту (°)"),
 "invalid_tracking_params": ("Use elevação de 0° a 90° e tolerância de 0,1° a 15°.", "Use an elevation from 0° to 90° and tolerance from 0.1° to 15°.", "Use elevación de 0° a 90° y tolerancia de 0,1° a 15°.", "Elevation 0° bis 90°, Toleranz 0,1° bis 15°.", "Угол места 0°–90°, допуск 0,1°–15°."),
 "tracking_owner": ("Rastreamento por {host}", "Tracking from {host}", "Seguimiento desde {host}", "Nachführung von {host}", "Слежение от {host}"),
 "tracking_clients": ("Clientes TCP conectados: {count}", "TCP clients connected: {count}", "Clientes TCP conectados: {count}", "TCP-Clients verbunden: {count}", "Подключено TCP-клиентов: {count}"),
 "tracking_paused": ("Controle TCP suspenso.", "TCP control paused.", "Control TCP en pausa.", "TCP-Steuerung pausiert.", "Управление TCP приостановлено."),
 "tracking_rearm": ("Rearmar controle TCP", "Rearm TCP control", "Reactivar control TCP", "TCP-Steuerung freigeben", "Возобновить управление TCP"),
}


class Translator:
    def __init__(self, language="pt"):
        self.language = language if language in LANGUAGES else "pt"

    def __call__(self, key, **values):
        row = TEXT.get(key)
        template = row[ORDER.index(self.language)] if row else str(key)
        return template.format(**values)

    def error(self, error, **values):
        text = str(error)
        if text.startswith("Grid inválido."):
            return self("invalid_grid")
        if text.startswith("Destino coincide"):
            return self("same_destination")
        number = re.fullmatch(r"(.+): informe um número de (.+) a (.+)\.", text)
        if number:
            field, low, high = number.groups()
            key = {"Latitude do mapa": "latitude", "Longitude": "longitude",
                   "Abertura do feixe": "beam_label"}.get(field)
            return self("invalid_number", field=self(key) if key else field, low=low, high=high)
        return self(text, **values)


def flag_image(language, width=24, height=16):
    """Bandeiras desenhadas como ativos da interface, sem depender de emoji."""
    scale = 4
    w, h = width*scale, height*scale
    image = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(image)
    if language in ("de", "ru"):
        colors = ("#111111", "#d31328", "#ffce00") if language == "de" else ("white", "#17469e", "#d52b1e")
        for i, color in enumerate(colors):
            d.rectangle((0, round(h*i/3), w, round(h*(i+1)/3)), fill=color)
    elif language == "es":
        d.rectangle((0, 0, w, h), fill="#aa151b")
        d.rectangle((0, h//4, w, 3*h//4), fill="#f1bf00")
        d.rectangle((w//4-5, h//2-7, w//4+5, h//2+8), fill="#aa151b")
        d.rectangle((w//4-7, h//2-9, w//4+7, h//2-6), fill="#c9981d")
    elif language == "pt":
        d.rectangle((0, 0, w, h), fill="#009b3a")
        d.polygon([(w//2, 5), (w-7, h//2), (w//2, h-5), (7, h//2)], fill="#ffdf00")
        r = h*.26
        d.ellipse((w/2-r, h/2-r, w/2+r, h/2+r), fill="#002776")
        d.arc((w/2-r-4, h/2-r+7, w/2+r+4, h/2+r+4), 195, 340, fill="white", width=3)
        for x, y in ((.47,.55),(.56,.58),(.48,.64),(.55,.45)):
            d.ellipse((w*x-1,h*y-1,w*x+1,h*y+1),fill="white")
    else:
        for i in range(13):
            d.rectangle((0, round(h*i/13), w, round(h*(i+1)/13)), fill="#b22234" if i%2 == 0 else "white")
        d.rectangle((0, 0, int(w*.42), int(h*7/13)), fill="#3c3b6e")
        for row in range(5):
            for col in range(6):
                x=(col+.5)*w*.42/6; y=(row+.5)*h*7/13/5
                d.ellipse((x-1,y-1,x+1,y+1),fill="white")
    return image.resize((width,height), Image.Resampling.LANCZOS)
