-- Datos de prueba SignaFree: alfabeto, números, saludos, emergencia, familia y colores
-- Idempotente: se puede correr varias veces sin duplicar
-- Nota: precision_minima va entre 0 y 1 (0.70 = 70%)

BEGIN;

-- 1. Tipos de categoría
INSERT INTO tipos_categoria (valor, etiqueta, icono, color, activo, creado_por_id)
VALUES
  ('alfabeto', 'Alfabeto', 'bi-alphabet', '#3B82F6', true, 1),
  ('numeros', 'Números', 'bi-123', '#F59E0B', true, 1),
  ('vocabulario', 'Vocabulario', 'bi-book', '#10B981', true, 1)
ON CONFLICT (valor) DO NOTHING;

-- 2. Categorías
INSERT INTO categorias (nombre, tipo_id, descripcion, icono, color, orden, nivel_requerido, activa, creado_por_id)
VALUES
  ('Alfabeto',    (SELECT id FROM tipos_categoria WHERE valor='alfabeto'),   'Las 26 letras del alfabeto en LSP',       'bi-alphabet',          '#3B82F6', 1, 1, true, 1),
  ('Números',     (SELECT id FROM tipos_categoria WHERE valor='numeros'),    'Números del 0 al 10 en LSP',              'bi-123',               '#F59E0B', 2, 1, true, 1),
  ('Saludos',     (SELECT id FROM tipos_categoria WHERE valor='vocabulario'),'Saludos y despedidas en LSP',             'bi-hand-thumbs-up',    '#10B981', 3, 1, true, 1),
  ('Emergencia',  (SELECT id FROM tipos_categoria WHERE valor='vocabulario'),'Palabras de auxilio y emergencia en LSP', 'bi-exclamation-triangle','#EF4444', 4, 1, true, 1),
  ('Familia',     (SELECT id FROM tipos_categoria WHERE valor='vocabulario'),'Miembros de la familia en LSP',           'bi-people',            '#8B5CF6', 5, 1, true, 1),
  ('Colores',     (SELECT id FROM tipos_categoria WHERE valor='vocabulario'),'Colores básicos en LSP',                  'bi-palette',           '#EC4899', 6, 1, true, 1)
ON CONFLICT (nombre) DO NOTHING;

-- 3. Lecciones
INSERT INTO lecciones (categoria_id, titulo, descripcion, sena, orden, nivel_dificultad, activa, bloqueada, puntos_base, puntos_perfecto, creado_por_id)
SELECT c.id, v.titulo, v.descripcion, v.sena, v.orden, v.nivel, true, false, 10, 20, 1
FROM (VALUES
  ('Alfabeto',   'Alfabeto A-Z',        'Aprende las 26 letras del alfabeto en LSP',           'A-Z',         1, 1),
  ('Números',    'Números 0-10',        'Aprende los números del 0 al 10 en LSP',              '0-10',        1, 1),
  ('Saludos',    'Saludos y Cortesía',  'Saludos y despedidas básicas en LSP',                 'HOLA',        1, 1),
  ('Emergencia', 'Palabras de Auxilio', 'Cómo pedir ayuda y expresar emergencias en LSP',      'AYUDA',       1, 1),
  ('Familia',    'Mi Familia',          'Aprende a nombrar a los miembros de tu familia en LSP','FAMILIA',     1, 1),
  ('Colores',    'Colores Básicos',     'Aprende los colores más comunes en LSP',              'COLORES',     1, 1)
) AS v(cat_nombre, titulo, descripcion, sena, orden, nivel)
JOIN categorias c ON c.nombre = v.cat_nombre
WHERE NOT EXISTS (SELECT 1 FROM lecciones l WHERE l.titulo = v.titulo);

-- 4. Clases: Alfabeto A-Z
INSERT INTO clases (leccion_id, titulo, descripcion, contenido_texto, sena, tipo_video, video_url, orden, duracion_estimada, requiere_practica, intentos_minimos, precision_minima, activa, creado_por_id)
SELECT l.id, v.titulo, v.descripcion, v.contenido, v.sena, 'YOUTUBE'::tipovideo, 'https://www.youtube.com/watch?v=dQw4w9WgXcQ', v.orden, 120, true, 3, 0.70, true, 1
FROM (VALUES
  ('Alfabeto A-Z', 'Letra A', 'Cómo se hace la letra A', 'Se forma un puño con el pulgar al costado.', 'A', 1),
  ('Alfabeto A-Z', 'Letra B', 'Cómo se hace la letra B', 'Mano abierta con los dedos juntos y el pulgar hacia adentro.', 'B', 2),
  ('Alfabeto A-Z', 'Letra C', 'Cómo se hace la letra C', 'Se curva la mano formando una C.', 'C', 3),
  ('Alfabeto A-Z', 'Letra D', 'Cómo se hace la letra D', 'Dedo índice arriba, los demás dedos tocan el pulgar.', 'D', 4),
  ('Alfabeto A-Z', 'Letra E', 'Cómo se hace la letra E', 'Dedos doblados tocando el pulgar.', 'E', 5),
  ('Alfabeto A-Z', 'Letra F', 'Cómo se hace la letra F', 'Índice y pulgar unidos formando un círculo.', 'F', 6),
  ('Alfabeto A-Z', 'Letra G', 'Cómo se hace la letra G', 'Puño con el índice apuntando hacia adelante.', 'G', 7),
  ('Alfabeto A-Z', 'Letra H', 'Cómo se hace la letra H', 'Índice y medio extendidos juntos.', 'H', 8),
  ('Alfabeto A-Z', 'Letra I', 'Cómo se hace la letra I', 'Meñique extendido hacia arriba.', 'I', 9),
  ('Alfabeto A-Z', 'Letra J', 'Cómo se hace la letra J', 'Meñique extendido dibujando una J.', 'J', 10),
  ('Alfabeto A-Z', 'Letra K', 'Cómo se hace la letra K', 'Índice y medio arriba, pulgar entre ellos.', 'K', 11),
  ('Alfabeto A-Z', 'Letra L', 'Cómo se hace la letra L', 'Índice y pulgar formando una L.', 'L', 12),
  ('Alfabeto A-Z', 'Letra M', 'Cómo se hace la letra M', 'Tres dedos sobre el pulgar.', 'M', 13),
  ('Alfabeto A-Z', 'Letra N', 'Cómo se hace la letra N', 'Dos dedos sobre el pulgar.', 'N', 14),
  ('Alfabeto A-Z', 'Letra Ñ', 'Cómo se hace la letra Ñ', 'Como la N pero con movimiento ondulado.', 'Ñ', 15),
  ('Alfabeto A-Z', 'Letra O', 'Cómo se hace la letra O', 'Dedos curvados formando una O.', 'O', 16),
  ('Alfabeto A-Z', 'Letra P', 'Cómo se hace la letra P', 'Índice apuntando hacia abajo, pulgar al lado.', 'P', 17),
  ('Alfabeto A-Z', 'Letra Q', 'Cómo se hace la letra Q', 'Índice y pulgar apuntando hacia abajo.', 'Q', 18),
  ('Alfabeto A-Z', 'Letra R', 'Cómo se hace la letra R', 'Índice y medio cruzados.', 'R', 19),
  ('Alfabeto A-Z', 'Letra S', 'Cómo se hace la letra S', 'Puño cerrado con el pulgar al frente.', 'S', 20),
  ('Alfabeto A-Z', 'Letra T', 'Cómo se hace la letra T', 'Pulgar entre índice y medio.', 'T', 21),
  ('Alfabeto A-Z', 'Letra U', 'Cómo se hace la letra U', 'Índice y medio juntos hacia arriba.', 'U', 22),
  ('Alfabeto A-Z', 'Letra V', 'Cómo se hace la letra V', 'Índice y medio separados en V.', 'V', 23),
  ('Alfabeto A-Z', 'Letra W', 'Cómo se hace la letra W', 'Índice, medio y anular extendidos.', 'W', 24),
  ('Alfabeto A-Z', 'Letra X', 'Cómo se hace la letra X', 'Índice doblado formando una X.', 'X', 25),
  ('Alfabeto A-Z', 'Letra Y', 'Cómo se hace la letra Y', 'Pulgar y meñique extendidos.', 'Y', 26),
  ('Alfabeto A-Z', 'Letra Z', 'Cómo se hace la letra Z', 'Índice dibujando una Z en el aire.', 'Z', 27)
) AS v(lec_titulo, titulo, descripcion, contenido, sena, orden)
JOIN lecciones l ON l.titulo = v.lec_titulo
WHERE NOT EXISTS (SELECT 1 FROM clases c WHERE c.titulo = v.titulo);

-- 5. Clases: Números 0-10
INSERT INTO clases (leccion_id, titulo, descripcion, contenido_texto, sena, tipo_video, video_url, orden, duracion_estimada, requiere_practica, intentos_minimos, precision_minima, activa, creado_por_id)
SELECT l.id, v.titulo, v.descripcion, v.contenido, v.sena, 'YOUTUBE'::tipovideo, 'https://www.youtube.com/watch?v=dQw4w9WgXcQ', v.orden, 120, true, 3, 0.70, true, 1
FROM (VALUES
  ('Números 0-10', 'Número 0',  'Cómo se hace el 0',  'Círculo con índice y pulgar.', '0',  1),
  ('Números 0-10', 'Número 1',  'Cómo se hace el 1',  'Índice extendido.', '1',  2),
  ('Números 0-10', 'Número 2',  'Cómo se hace el 2',  'Índice y medio extendidos.', '2',  3),
  ('Números 0-10', 'Número 3',  'Cómo se hace el 3',  'Pulgar, índice y medio extendidos.', '3',  4),
  ('Números 0-10', 'Número 4',  'Cómo se hace el 4',  'Cuatro dedos extendidos sin el pulgar.', '4',  5),
  ('Números 0-10', 'Número 5',  'Cómo se hace el 5',  'Mano abierta con los cinco dedos.', '5',  6),
  ('Números 0-10', 'Número 6',  'Cómo se hace el 6',  'Pulgar y meñique extendidos.', '6',  7),
  ('Números 0-10', 'Número 7',  'Cómo se hace el 7',  'Pulgar, índice y medio juntos.', '7',  8),
  ('Números 0-10', 'Número 8',  'Cómo se hace el 8',  'Pulgar, índice y medio extendidos.', '8',  9),
  ('Números 0-10', 'Número 9',  'Cómo se hace el 9',  'Índice y pulgar formando un círculo, los demás extendidos.', '9',  10),
  ('Números 0-10', 'Número 10', 'Cómo se hace el 10', 'Puño cerrado con el pulgar arriba.', '10', 11)
) AS v(lec_titulo, titulo, descripcion, contenido, sena, orden)
JOIN lecciones l ON l.titulo = v.lec_titulo
WHERE NOT EXISTS (SELECT 1 FROM clases c WHERE c.titulo = v.titulo);

-- 6. Clases: Saludos
INSERT INTO clases (leccion_id, titulo, descripcion, contenido_texto, sena, tipo_video, video_url, orden, duracion_estimada, requiere_practica, intentos_minimos, precision_minima, activa, creado_por_id)
SELECT l.id, v.titulo, v.descripcion, v.contenido, v.sena, 'YOUTUBE'::tipovideo, 'https://www.youtube.com/watch?v=dQw4w9WgXcQ', v.orden, 120, true, 3, 0.70, true, 1
FROM (VALUES
  ('Saludos y Cortesía', 'Hola',          'Cómo decir hola en LSP',          'Mano abierta que se agita a la altura de la cabeza.', 'HOLA',          1),
  ('Saludos y Cortesía', 'Buenos días',   'Cómo decir buenos días en LSP',   'Mano subiendo como el sol naciente.',                 'BUENOS_DIAS',   2),
  ('Saludos y Cortesía', 'Buenas tardes', 'Cómo decir buenas tardes en LSP', 'Mano bajando como el sol en la tarde.',               'BUENAS_TARDES', 3),
  ('Saludos y Cortesía', 'Buenas noches', 'Cómo decir buenas noches en LSP', 'Mano cerrada bajando como la luna.',                  'BUENAS_NOCHEZ', 4),
  ('Saludos y Cortesía', 'Adiós',         'Cómo decir adiós en LSP',         'Mano abierta que se agita al frente.',                'ADIOS',         5),
  ('Saludos y Cortesía', 'Hasta luego',   'Cómo decir hasta luego en LSP',   'Mano con gesto de espera.',                           'HASTA_LUEGO',   6)
) AS v(lec_titulo, titulo, descripcion, contenido, sena, orden)
JOIN lecciones l ON l.titulo = v.lec_titulo
WHERE NOT EXISTS (SELECT 1 FROM clases c WHERE c.titulo = v.titulo);

-- 7. Clases: Emergencia
INSERT INTO clases (leccion_id, titulo, descripcion, contenido_texto, sena, tipo_video, video_url, orden, duracion_estimada, requiere_practica, intentos_minimos, precision_minima, activa, creado_por_id)
SELECT l.id, v.titulo, v.descripcion, v.contenido, v.sena, 'YOUTUBE'::tipovideo, 'https://www.youtube.com/watch?v=dQw4w9WgXcQ', v.orden, 120, true, 3, 0.70, true, 1
FROM (VALUES
  ('Palabras de Auxilio', 'Ayuda',     'Cómo pedir ayuda en LSP',           'Mano abierta sobre el pecho que sube.',         'AYUDA',     1),
  ('Palabras de Auxilio', 'Emergencia','Cómo decir emergencia en LSP',      'Mano en puño que golpea la palma.',             'EMERGENCIA',2),
  ('Palabras de Auxilio', 'Peligro',   'Cómo decir peligro en LSP',         'Índice que cruza la garganta.',                 'PELIGRO',   3),
  ('Palabras de Auxilio', 'Médico',    'Cómo decir médico en LSP',          'Dos dedos sobre la muñeca como tomando pulso.', 'MEDICO',    4),
  ('Palabras de Auxilio', 'Policía',   'Cómo decir policía en LSP',         'Mano al pecho como tocando una placa.',         'POLICIA',   5),
  ('Palabras de Auxilio', 'Fuego',     'Cómo decir fuego en LSP',           'Manos que suben moviéndose como llamas.',       'FUEGO',     6),
  ('Palabras de Auxilio', 'Auxilio',   'Cómo pedir auxilio en LSP',         'Ambas manos abiertas hacia arriba.',            'AUXILIO',   7),
  ('Palabras de Auxilio', 'Llamar',    'Cómo decir llamar en LSP',          'Puño junto a la oreja como un teléfono.',       'LLAMAR',    8)
) AS v(lec_titulo, titulo, descripcion, contenido, sena, orden)
JOIN lecciones l ON l.titulo = v.lec_titulo
WHERE NOT EXISTS (SELECT 1 FROM clases c WHERE c.titulo = v.titulo);

-- 8. Clases: Familia
INSERT INTO clases (leccion_id, titulo, descripcion, contenido_texto, sena, tipo_video, video_url, orden, duracion_estimada, requiere_practica, intentos_minimos, precision_minima, activa, creado_por_id)
SELECT l.id, v.titulo, v.descripcion, v.contenido, v.sena, 'YOUTUBE'::tipovideo, 'https://www.youtube.com/watch?v=dQw4w9WgXcQ', v.orden, 120, true, 3, 0.70, true, 1
FROM (VALUES
  ('Mi Familia', 'Mamá',    'Cómo decir mamá en LSP',    'Mano cerca del mentón.',                 'MAMA',    1),
  ('Mi Familia', 'Papá',    'Cómo decir papá en LSP',    'Mano cerca de la frente.',               'PAPA',    2),
  ('Mi Familia', 'Hermano', 'Cómo decir hermano en LSP', 'Índice y medio juntos cerca de la cara.', 'HERMANO', 3),
  ('Mi Familia', 'Hermana', 'Cómo decir hermana en LSP', 'Índice y medio juntos cerca de la mejilla.','HERMANA',4),
  ('Mi Familia', 'Hijo',    'Cómo decir hijo en LSP',    'Mano bajando desde el pecho.',           'HIJO',    5),
  ('Mi Familia', 'Hija',    'Cómo decir hija en LSP',    'Mano bajando desde el pecho con meñique.','HIJA',   6)
) AS v(lec_titulo, titulo, descripcion, contenido, sena, orden)
JOIN lecciones l ON l.titulo = v.lec_titulo
WHERE NOT EXISTS (SELECT 1 FROM clases c WHERE c.titulo = v.titulo);

-- 9. Clases: Colores
INSERT INTO clases (leccion_id, titulo, descripcion, contenido_texto, sena, tipo_video, video_url, orden, duracion_estimada, requiere_practica, intentos_minimos, precision_minima, activa, creado_por_id)
SELECT l.id, v.titulo, v.descripcion, v.contenido, v.sena, 'YOUTUBE'::tipovideo, 'https://www.youtube.com/watch?v=dQw4w9WgXcQ', v.orden, 120, true, 3, 0.70, true, 1
FROM (VALUES
  ('Colores Básicos', 'Rojo',    'Cómo decir rojo en LSP',    'Índice sobre los labios.',              'ROJO',    1),
  ('Colores Básicos', 'Azul',    'Cómo decir azul en LSP',    'Mano girando cerca de la mejilla.',     'AZUL',    2),
  ('Colores Básicos', 'Verde',   'Cómo decir verde en LSP',   'Mano agitándose hacia arriba.',         'VERDE',   3),
  ('Colores Básicos', 'Amarillo','Cómo decir amarillo en LSP','Mano girando cerca del pecho.',         'AMARILLO',4),
  ('Colores Básicos', 'Negro',   'Cómo decir negro en LSP',   'Dedo sobre la ceja.',                   'NEGRO',   5),
  ('Colores Básicos', 'Blanco',  'Cómo decir blanco en LSP',  'Mano abierta saliendo del pecho.',      'BLANCO',  6),
  ('Colores Básicos', 'Naranja', 'Cómo decir naranja en LSP', 'Puño apretando la mejilla.',            'NARANJA', 7),
  ('Colores Básicos', 'Morado',  'Cómo decir morado en LSP',  'Mano con la letra M que se mueve.',     'MORADO',  8)
) AS v(lec_titulo, titulo, descripcion, contenido, sena, orden)
JOIN lecciones l ON l.titulo = v.lec_titulo
WHERE NOT EXISTS (SELECT 1 FROM clases c WHERE c.titulo = v.titulo);

COMMIT;