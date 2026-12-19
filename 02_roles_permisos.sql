\set ON_ERROR_STOP on
\getenv owner_pass SIGNAFREE_OWNER_PASSWORD
\getenv app_pass SIGNAFREE_APP_PASSWORD

SELECT format(
  'CREATE ROLE signafree_owner LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS',
  :'owner_pass')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'signafree_owner') \gexec

SELECT format(
  'CREATE ROLE signafree_app LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT',
  :'app_pass')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'signafree_app') \gexec

SELECT format('ALTER ROLE signafree_owner PASSWORD %L', :'owner_pass') \gexec
SELECT format('ALTER ROLE signafree_app PASSWORD %L', :'app_pass') \gexec

DO $$
DECLARE
  r text;
BEGIN
  FOREACH r IN ARRAY ARRAY['rol_bd_auth', 'rol_bd_usuario', 'rol_bd_admin', 'rol_bd_lectura']
  LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('CREATE ROLE %I NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS', r);
    END IF;
    EXECUTE format('GRANT %I TO signafree_app', r);
  END LOOP;
END
$$;

DO $$
BEGIN
  EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database());
  EXECUTE format('GRANT CONNECT ON DATABASE %I TO signafree_owner, signafree_app', current_database());
END
$$;

REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO signafree_owner, signafree_app,
  rol_bd_auth, rol_bd_usuario, rol_bd_admin, rol_bd_lectura;
GRANT CREATE ON SCHEMA public TO signafree_owner;

DO $$
DECLARE
  t record;
BEGIN
  FOR t IN
    SELECT schemaname, tablename FROM pg_tables
    WHERE schemaname = 'public' AND tableowner <> 'signafree_owner'
  LOOP
    EXECUTE format('ALTER TABLE %I.%I OWNER TO signafree_owner', t.schemaname, t.tablename);
  END LOOP;
END
$$;

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC, rol_bd_auth, rol_bd_usuario, rol_bd_admin, rol_bd_lectura;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC, rol_bd_auth, rol_bd_usuario, rol_bd_admin, rol_bd_lectura;

ALTER DEFAULT PRIVILEGES FOR ROLE signafree_owner IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO rol_bd_admin;
ALTER DEFAULT PRIVILEGES FOR ROLE signafree_owner IN SCHEMA public
  GRANT SELECT ON TABLES TO rol_bd_lectura;
ALTER DEFAULT PRIVILEGES FOR ROLE signafree_owner IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO rol_bd_auth, rol_bd_usuario, rol_bd_admin;

CREATE OR REPLACE FUNCTION public.app_usuario_id()
RETURNS integer
LANGUAGE sql
STABLE
AS $$
  SELECT nullif(current_setting('app.usuario_id', true), '')::integer
$$;

ALTER FUNCTION public.app_usuario_id() OWNER TO signafree_owner;
REVOKE ALL ON FUNCTION public.app_usuario_id() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.app_usuario_id()
  TO rol_bd_auth, rol_bd_usuario, rol_bd_admin, rol_bd_lectura;

GRANT SELECT ON roles, permisos, rol_permisos TO rol_bd_auth;
GRANT SELECT, INSERT, UPDATE ON usuarios TO rol_bd_auth;
GRANT SELECT, INSERT, UPDATE, DELETE ON sesiones_usuario, tokens_recuperacion TO rol_bd_auth;

GRANT SELECT ON
  roles, permisos, rol_permisos, tipos_categoria, modelos_ia, modelo_clases_categoria, categorias,
  lecciones, clases, examenes, preguntas_examen, opciones_pregunta, categorias_dataset,
  senas_categoria, menu_items
TO rol_bd_usuario;

GRANT SELECT (
  id, rol_id, nombre_usuario, email, activo, verificado,
  creado_por_id, actualizado_por_id, fecha_creacion, fecha_actualizacion
) ON usuarios TO rol_bd_usuario;

GRANT UPDATE (
  nombre_usuario, email, password_hash, fecha_actualizacion
) ON usuarios TO rol_bd_usuario;

GRANT SELECT, INSERT, UPDATE ON
  practicas, progreso_lecciones, progreso_clases,
  calibraciones_usuario, sesiones_estudio, videos_dataset
TO rol_bd_usuario;

GRANT SELECT, INSERT ON tickets_soporte TO rol_bd_usuario;
GRANT UPDATE (estado, fecha_actualizacion, fecha_cierre) ON tickets_soporte TO rol_bd_usuario;
GRANT SELECT, INSERT ON tickets_comentarios TO rol_bd_usuario;

GRANT SELECT, INSERT ON tickets_soporte TO rol_bd_auth;
GRANT SELECT ON tickets_comentarios TO rol_bd_auth;
GRANT SELECT, INSERT ON resultados_examenes TO rol_bd_usuario;
GRANT SELECT, INSERT ON respuestas_examen TO rol_bd_usuario;
GRANT SELECT ON canary_deployment TO rol_bd_usuario;

CREATE OR REPLACE FUNCTION public.tickets_asignar_codigo()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  NEW.codigo := 'TCK-' || to_char(now(), 'YYYY') || '-' || lpad(NEW.id::text, 6, '0');
  RETURN NEW;
END
$$;

ALTER FUNCTION public.tickets_asignar_codigo() OWNER TO signafree_owner;

DROP TRIGGER IF EXISTS trg_tickets_codigo ON public.tickets_soporte;
CREATE TRIGGER trg_tickets_codigo
  BEFORE INSERT ON public.tickets_soporte
  FOR EACH ROW EXECUTE FUNCTION public.tickets_asignar_codigo();

GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO rol_bd_admin;

DO $$
DECLARE
  t record;
BEGIN
  FOR t IN
    SELECT tablename FROM pg_tables
    WHERE schemaname = 'public'
      AND tablename NOT IN ('sesiones_usuario', 'tokens_recuperacion', 'usuarios')
  LOOP
    EXECUTE format('GRANT SELECT ON public.%I TO rol_bd_lectura', t.tablename);
  END LOOP;
END
$$;

GRANT SELECT (
  id, rol_id, nombre_usuario, email, activo, verificado,
  creado_por_id, actualizado_por_id, fecha_creacion, fecha_actualizacion
) ON usuarios TO rol_bd_lectura;

GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO rol_bd_auth, rol_bd_usuario, rol_bd_admin;

DO $$
DECLARE
  t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'usuarios', 'practicas', 'progreso_lecciones', 'progreso_clases',
    'resultados_examenes', 'respuestas_examen', 'calibraciones_usuario',
    'sesiones_estudio', 'videos_dataset', 'tickets_soporte', 'tickets_comentarios'
  ]
  LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('DROP POLICY IF EXISTS p_admin ON public.%I', t);
    EXECUTE format('DROP POLICY IF EXISTS p_lectura ON public.%I', t);
    EXECUTE format('CREATE POLICY p_admin ON public.%I FOR ALL TO rol_bd_admin USING (true) WITH CHECK (true)', t);
    EXECUTE format('CREATE POLICY p_lectura ON public.%I FOR SELECT TO rol_bd_lectura USING (true)', t);
  END LOOP;

  FOREACH t IN ARRAY ARRAY[
    'practicas', 'resultados_examenes',
    'calibraciones_usuario', 'sesiones_estudio', 'videos_dataset',
    'progreso_lecciones', 'progreso_clases'
  ]
  LOOP
    EXECUTE format('DROP POLICY IF EXISTS p_usuario_propio ON public.%I', t);
    EXECUTE format(
      'CREATE POLICY p_usuario_propio ON public.%I FOR ALL TO rol_bd_usuario
         USING (usuario_id = public.app_usuario_id())
         WITH CHECK (usuario_id = public.app_usuario_id())', t);
  END LOOP;

  FOREACH t IN ARRAY ARRAY['progreso_lecciones', 'progreso_clases']
  LOOP
    EXECUTE format('DROP POLICY IF EXISTS p_usuario_lectura ON public.%I', t);
    EXECUTE format('CREATE POLICY p_usuario_lectura ON public.%I FOR SELECT TO rol_bd_usuario USING (true)', t);
  END LOOP;
END
$$;

DROP POLICY IF EXISTS p_respuestas_propias ON public.respuestas_examen;
CREATE POLICY p_respuestas_propias ON public.respuestas_examen
  FOR ALL TO rol_bd_usuario
  USING (EXISTS (
    SELECT 1 FROM public.resultados_examenes r
    WHERE r.id = respuestas_examen.resultado_id
      AND r.usuario_id = public.app_usuario_id()))
  WITH CHECK (EXISTS (
    SELECT 1 FROM public.resultados_examenes r
    WHERE r.id = respuestas_examen.resultado_id
      AND r.usuario_id = public.app_usuario_id()));

DROP POLICY IF EXISTS p_tickets_propios ON public.tickets_soporte;
CREATE POLICY p_tickets_propios ON public.tickets_soporte
  FOR ALL TO rol_bd_usuario
  USING (usuario_id = public.app_usuario_id())
  WITH CHECK (usuario_id = public.app_usuario_id());

DROP POLICY IF EXISTS p_tickets_auth_insert ON public.tickets_soporte;
CREATE POLICY p_tickets_auth_insert ON public.tickets_soporte
  FOR INSERT TO rol_bd_auth WITH CHECK (usuario_id IS NULL);

DROP POLICY IF EXISTS p_tickets_auth_select ON public.tickets_soporte;
CREATE POLICY p_tickets_auth_select ON public.tickets_soporte
  FOR SELECT TO rol_bd_auth USING (true);

DROP POLICY IF EXISTS p_comentarios_propios ON public.tickets_comentarios;
CREATE POLICY p_comentarios_propios ON public.tickets_comentarios
  FOR ALL TO rol_bd_usuario
  USING (EXISTS (SELECT 1 FROM public.tickets_soporte t
                 WHERE t.id = ticket_id AND t.usuario_id = public.app_usuario_id()))
  WITH CHECK (es_soporte = false AND es_interno = false AND EXISTS (
                 SELECT 1 FROM public.tickets_soporte t
                 WHERE t.id = ticket_id AND t.usuario_id = public.app_usuario_id()));

DROP POLICY IF EXISTS p_comentarios_auth ON public.tickets_comentarios;
CREATE POLICY p_comentarios_auth ON public.tickets_comentarios
  FOR SELECT TO rol_bd_auth USING (es_interno = false);

DROP POLICY IF EXISTS p_auth ON public.usuarios;
DROP POLICY IF EXISTS p_usuario_lectura ON public.usuarios;
DROP POLICY IF EXISTS p_usuario_propio ON public.usuarios;

CREATE POLICY p_auth ON public.usuarios
  FOR ALL TO rol_bd_auth USING (true) WITH CHECK (true);
CREATE POLICY p_usuario_lectura ON public.usuarios
  FOR SELECT TO rol_bd_usuario USING (true);
CREATE POLICY p_usuario_propio ON public.usuarios
  FOR UPDATE TO rol_bd_usuario
  USING (id = public.app_usuario_id())
  WITH CHECK (id = public.app_usuario_id());

CREATE OR REPLACE FUNCTION public.nombre_rol_bd(p_codigo text)
RETURNS text
LANGUAGE sql
IMMUTABLE
AS $$
  SELECT 'rol_app_' || left(regexp_replace(lower(p_codigo), '[^a-z0-9_]', '_', 'g'), 50)
$$;

CREATE OR REPLACE FUNCTION public.mapa_permiso_tablas()
RETURNS TABLE (permiso text, tabla text, privilegios text)
LANGUAGE sql
IMMUTABLE
AS $$
  SELECT * FROM (VALUES
    ('admin.categorias.gestionar', 'categorias', 'SELECT,INSERT,UPDATE,DELETE'),
    ('admin.categorias.gestionar', 'senas_categoria', 'SELECT,INSERT,UPDATE,DELETE'),
    ('admin.dashboard.ver', 'usuarios', 'SELECT'),
    ('admin.dashboard.ver', 'practicas', 'SELECT'),
    ('admin.dashboard.ver', 'progreso_lecciones', 'SELECT'),
    ('admin.dashboard.ver', 'progreso_clases', 'SELECT'),
    ('admin.dashboard.ver', 'resultados_examenes', 'SELECT'),
    ('admin.dashboard.ver', 'respuestas_examen', 'SELECT'),
    ('admin.dashboard.ver', 'sesiones_estudio', 'SELECT'),
    ('admin.dashboard.ver', 'videos_dataset', 'SELECT'),
    ('admin.dashboard.ver', 'modelos_ia', 'SELECT'),
    ('admin.dashboard.ver', 'modelo_clases_categoria', 'SELECT'),
    ('admin.examenes.gestionar', 'examenes', 'SELECT,INSERT,UPDATE,DELETE'),
    ('admin.examenes.gestionar', 'preguntas_examen', 'SELECT,INSERT,UPDATE,DELETE'),
    ('admin.examenes.gestionar', 'opciones_pregunta', 'SELECT,INSERT,UPDATE,DELETE'),
    ('admin.examenes.gestionar', 'resultados_examenes', 'SELECT'),
    ('admin.examenes.gestionar', 'respuestas_examen', 'SELECT'),
    ('admin.lecciones.gestionar', 'lecciones', 'SELECT,INSERT,UPDATE,DELETE'),
    ('admin.menu.gestionar', 'menu_items', 'SELECT,INSERT,UPDATE,DELETE'),
    ('admin.reportes.ver', 'usuarios', 'SELECT'),
    ('admin.reportes.ver', 'practicas', 'SELECT'),
    ('admin.reportes.ver', 'progreso_lecciones', 'SELECT'),
    ('admin.reportes.ver', 'progreso_clases', 'SELECT'),
    ('admin.reportes.ver', 'resultados_examenes', 'SELECT'),
    ('admin.reportes.ver', 'respuestas_examen', 'SELECT'),
    ('admin.reportes.ver', 'sesiones_estudio', 'SELECT'),
    ('admin.roles.gestionar', 'roles', 'SELECT,INSERT,UPDATE,DELETE'),
    ('admin.roles.gestionar', 'permisos', 'SELECT,INSERT,UPDATE,DELETE'),
    ('admin.roles.gestionar', 'rol_permisos', 'SELECT,INSERT,UPDATE,DELETE'),
    ('admin.usuarios.listar', 'usuarios', 'SELECT'),
    ('admin.usuarios.ver', 'usuarios', 'SELECT'),
    ('admin.usuarios.ver_estadisticas', 'usuarios', 'SELECT'),
    ('admin.usuarios.ver_estadisticas', 'practicas', 'SELECT'),
    ('admin.usuarios.ver_estadisticas', 'progreso_lecciones', 'SELECT'),
    ('admin.usuarios.ver_estadisticas', 'progreso_clases', 'SELECT'),
    ('admin.usuarios.ver_estadisticas', 'resultados_examenes', 'SELECT'),
    ('admin.usuarios.ver_estadisticas', 'respuestas_examen', 'SELECT'),
    ('admin.usuarios.ver_estadisticas', 'sesiones_estudio', 'SELECT'),
    ('admin.usuarios.editar', 'usuarios', 'SELECT,UPDATE'),
    ('admin.usuarios.cambiar_estado', 'usuarios', 'SELECT,UPDATE'),
    ('admin.usuarios.asignar_rol', 'usuarios', 'SELECT,UPDATE'),
    ('admin.usuarios.eliminar', 'usuarios', 'SELECT,DELETE'),
    ('admin.usuarios.eliminar', 'sesiones_usuario', 'SELECT,DELETE'),
    ('admin.usuarios.eliminar', 'tokens_recuperacion', 'SELECT,DELETE'),
    ('admin.usuarios.eliminar', 'progreso_clases', 'SELECT,DELETE'),
    ('admin.usuarios.eliminar', 'progreso_lecciones', 'SELECT,DELETE'),
    ('admin.usuarios.eliminar', 'resultados_examenes', 'SELECT,DELETE'),
    ('admin.usuarios.eliminar', 'respuestas_examen', 'SELECT,DELETE'),
    ('admin.usuarios.eliminar', 'practicas', 'SELECT,DELETE'),
    ('admin.usuarios.eliminar', 'sesiones_estudio', 'SELECT,DELETE'),
    ('admin.usuarios.eliminar', 'calibraciones_usuario', 'SELECT,DELETE'),
    ('admin.archivos.limpiar', 'videos_dataset', 'SELECT'),
    ('admin.archivos.limpiar', 'practicas', 'SELECT'),
    ('categorias.gestionar_senas', 'senas_categoria', 'SELECT,INSERT,UPDATE,DELETE'),
    ('clases.crear', 'clases', 'SELECT,INSERT'),
    ('clases.editar', 'clases', 'SELECT,UPDATE'),
    ('clases.eliminar', 'clases', 'SELECT,DELETE'),
    ('dataset.categorias.gestionar', 'categorias_dataset', 'SELECT,INSERT,UPDATE,DELETE'),
    ('dataset.ver', 'videos_dataset', 'SELECT'),
    ('dataset.ver', 'categorias_dataset', 'SELECT'),
    ('dataset.videos.gestionar', 'videos_dataset', 'SELECT,INSERT,UPDATE,DELETE'),
    ('modelos.gestionar', 'modelos_ia', 'SELECT,INSERT,UPDATE,DELETE'),
    ('modelos.gestionar', 'modelo_clases_categoria', 'SELECT,INSERT,UPDATE,DELETE'),
    ('modelos.gestionar', 'modelo_video_entrenamiento', 'SELECT,INSERT,UPDATE,DELETE'),
    ('modelos.gestionar', 'videos_dataset', 'SELECT'),
    ('tipos_categoria.gestionar', 'tipos_categoria', 'SELECT,INSERT,UPDATE,DELETE'),
    ('admin.tickets.gestionar', 'tickets_soporte', 'SELECT,UPDATE'),
    ('admin.tickets.gestionar', 'tickets_comentarios', 'SELECT,INSERT'),
    ('admin.tickets.gestionar', 'usuarios', 'SELECT')
  ) AS m(permiso, tabla, privilegios)
$$;

CREATE OR REPLACE FUNCTION public.sincronizar_rol_bd(p_codigo text)
RETURNS text
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $fn$
DECLARE
  v_rol_id integer;
  v_rol_bd text;
  v_tablas_rls text[] := ARRAY[
    'usuarios', 'practicas', 'progreso_lecciones', 'progreso_clases',
    'resultados_examenes', 'calibraciones_usuario',
    'sesiones_estudio', 'videos_dataset', 'tickets_soporte', 'tickets_comentarios'
  ];
  v_cmd text;
  r record;
BEGIN
  SELECT id INTO v_rol_id FROM public.roles WHERE codigo = p_codigo;
  IF v_rol_id IS NULL THEN
    RAISE EXCEPTION 'El rol % no existe', p_codigo;
  END IF;

  IF p_codigo = 'admin' THEN
    RETURN 'rol_bd_admin';
  END IF;
  IF p_codigo = 'usuario' THEN
    RETURN 'rol_bd_usuario';
  END IF;

  v_rol_bd := public.nombre_rol_bd(p_codigo);

  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = v_rol_bd) THEN
    EXECUTE format(
      'CREATE ROLE %I NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT',
      v_rol_bd);
  END IF;

  EXECUTE format('GRANT rol_bd_usuario TO %I', v_rol_bd);
  EXECUTE format('GRANT %I TO signafree_app', v_rol_bd);

  FOR r IN
    SELECT p.policyname, p.tablename
    FROM pg_policies p
    WHERE p.schemaname = 'public' AND p.roles = ARRAY[v_rol_bd]::name[]
  LOOP
    EXECUTE format('DROP POLICY %I ON public.%I', r.policyname, r.tablename);
  END LOOP;

  EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA public FROM %I', v_rol_bd);
  EXECUTE format(
    'REVOKE ALL ON FUNCTION public.sincronizar_rol_bd(text), public.eliminar_rol_bd(text), public.sincronizar_todos_roles_bd() FROM %I',
    v_rol_bd);

  FOR r IN
    SELECT m.tabla, string_agg(DISTINCT c.cmd, ',') AS privs
    FROM public.rol_permisos rp
    JOIN public.permisos pe ON pe.id = rp.permiso_id
    JOIN public.mapa_permiso_tablas() m ON m.permiso = pe.codigo
    CROSS JOIN LATERAL unnest(string_to_array(m.privilegios, ',')) AS c(cmd)
    WHERE rp.rol_id = v_rol_id
    GROUP BY m.tabla
  LOOP
    EXECUTE format('GRANT %s ON public.%I TO %I', r.privs, r.tabla, v_rol_bd);

    IF r.tabla = ANY (v_tablas_rls) THEN
      FOREACH v_cmd IN ARRAY string_to_array(r.privs, ',')
      LOOP
        IF v_cmd = 'SELECT' THEN
          EXECUTE format(
            'CREATE POLICY %I ON public.%I FOR SELECT TO %I USING (true)',
            format('p_%s_%s', left(v_rol_bd, 40), lower(v_cmd)), r.tabla, v_rol_bd);
        ELSIF v_cmd = 'INSERT' THEN
          EXECUTE format(
            'CREATE POLICY %I ON public.%I FOR INSERT TO %I WITH CHECK (true)',
            format('p_%s_%s', left(v_rol_bd, 40), lower(v_cmd)), r.tabla, v_rol_bd);
        ELSIF v_cmd = 'UPDATE' THEN
          EXECUTE format(
            'CREATE POLICY %I ON public.%I FOR UPDATE TO %I USING (true) WITH CHECK (true)',
            format('p_%s_%s', left(v_rol_bd, 40), lower(v_cmd)), r.tabla, v_rol_bd);
        ELSIF v_cmd = 'DELETE' THEN
          EXECUTE format(
            'CREATE POLICY %I ON public.%I FOR DELETE TO %I USING (true)',
            format('p_%s_%s', left(v_rol_bd, 40), lower(v_cmd)), r.tabla, v_rol_bd);
        END IF;
      END LOOP;
    END IF;
  END LOOP;

  IF EXISTS (
    SELECT 1
    FROM public.rol_permisos rp
    JOIN public.permisos pe ON pe.id = rp.permiso_id
    WHERE rp.rol_id = v_rol_id AND pe.codigo = 'admin.roles.gestionar'
  ) THEN
    EXECUTE format(
      'GRANT EXECUTE ON FUNCTION public.sincronizar_rol_bd(text), public.eliminar_rol_bd(text), public.sincronizar_todos_roles_bd() TO %I',
      v_rol_bd);
  END IF;

  RETURN v_rol_bd;
END
$fn$;

CREATE OR REPLACE FUNCTION public.eliminar_rol_bd(p_codigo text)
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $fn$
DECLARE
  v_rol_bd text;
BEGIN
  IF p_codigo IN ('admin', 'usuario') THEN
    RAISE EXCEPTION 'No se puede eliminar el rol de base de datos de %', p_codigo;
  END IF;

  IF EXISTS (SELECT 1 FROM public.roles WHERE codigo = p_codigo) THEN
    RAISE EXCEPTION 'El rol % sigue existiendo', p_codigo;
  END IF;

  v_rol_bd := public.nombre_rol_bd(p_codigo);

  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = v_rol_bd) THEN
    EXECUTE format('DROP OWNED BY %I', v_rol_bd);
    EXECUTE format('DROP ROLE %I', v_rol_bd);
  END IF;
END
$fn$;

CREATE OR REPLACE FUNCTION public.sincronizar_todos_roles_bd()
RETURNS integer
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $fn$
DECLARE
  r record;
  v_total integer := 0;
BEGIN
  FOR r IN
    SELECT codigo FROM public.roles WHERE codigo NOT IN ('admin', 'usuario') ORDER BY id
  LOOP
    PERFORM public.sincronizar_rol_bd(r.codigo);
    v_total := v_total + 1;
  END LOOP;
  RETURN v_total;
END
$fn$;

REVOKE ALL ON FUNCTION public.nombre_rol_bd(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.mapa_permiso_tablas() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.sincronizar_rol_bd(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.eliminar_rol_bd(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.sincronizar_todos_roles_bd() FROM PUBLIC;

GRANT EXECUTE ON FUNCTION public.sincronizar_rol_bd(text) TO signafree_owner, rol_bd_admin;
GRANT EXECUTE ON FUNCTION public.eliminar_rol_bd(text) TO signafree_owner, rol_bd_admin;
GRANT EXECUTE ON FUNCTION public.sincronizar_todos_roles_bd() TO signafree_owner, rol_bd_admin;

SELECT public.sincronizar_todos_roles_bd() AS roles_sincronizados;

DO $$
DECLARE
  r record;
BEGIN
  IF NOT has_table_privilege('rol_bd_usuario', 'roles', 'SELECT')
     OR NOT has_table_privilege('rol_bd_usuario', 'permisos', 'SELECT')
     OR NOT has_table_privilege('rol_bd_usuario', 'rol_permisos', 'SELECT') THEN
    RAISE EXCEPTION 'rol_bd_usuario debe poder leer roles, permisos y rol_permisos';
  END IF;

  IF has_table_privilege('rol_bd_usuario', 'roles', 'INSERT,UPDATE,DELETE')
     OR has_table_privilege('rol_bd_usuario', 'permisos', 'INSERT,UPDATE,DELETE')
     OR has_table_privilege('rol_bd_usuario', 'rol_permisos', 'INSERT,UPDATE,DELETE') THEN
    RAISE EXCEPTION 'rol_bd_usuario no debe escribir en roles, permisos ni rol_permisos';
  END IF;

  IF has_table_privilege('rol_bd_usuario', 'sesiones_usuario', 'SELECT,INSERT,UPDATE,DELETE') THEN
    RAISE EXCEPTION 'rol_bd_usuario no debe acceder a sesiones_usuario';
  END IF;

  IF has_table_privilege('rol_bd_usuario', 'tokens_recuperacion', 'SELECT,INSERT,UPDATE,DELETE') THEN
    RAISE EXCEPTION 'rol_bd_usuario no debe acceder a tokens_recuperacion';
  END IF;

  IF has_table_privilege('rol_bd_usuario', 'usuarios', 'DELETE') THEN
    RAISE EXCEPTION 'rol_bd_usuario no debe borrar usuarios';
  END IF;

  IF has_column_privilege('rol_bd_usuario', 'usuarios', 'password_hash', 'SELECT') THEN
    RAISE EXCEPTION 'rol_bd_usuario no debe leer password_hash';
  END IF;

  IF has_table_privilege('rol_bd_lectura', 'sesiones_usuario', 'SELECT')
     OR has_table_privilege('rol_bd_lectura', 'tokens_recuperacion', 'SELECT')
     OR has_column_privilege('rol_bd_lectura', 'usuarios', 'password_hash', 'SELECT') THEN
    RAISE EXCEPTION 'rol_bd_lectura no debe leer sesiones, tokens ni password_hash';
  END IF;

  IF NOT has_table_privilege('rol_bd_auth', 'sesiones_usuario', 'SELECT,INSERT,UPDATE,DELETE')
     OR NOT has_table_privilege('rol_bd_auth', 'tokens_recuperacion', 'SELECT,INSERT,UPDATE,DELETE') THEN
    RAISE EXCEPTION 'rol_bd_auth debe gestionar sesiones_usuario y tokens_recuperacion';
  END IF;

  IF NOT has_table_privilege('rol_bd_admin', 'usuarios', 'DELETE') THEN
    RAISE EXCEPTION 'rol_bd_admin debe poder borrar usuarios';
  END IF;

  IF has_function_privilege('rol_bd_usuario', 'public.sincronizar_rol_bd(text)', 'EXECUTE')
     OR has_function_privilege('rol_bd_auth', 'public.sincronizar_rol_bd(text)', 'EXECUTE')
     OR has_function_privilege('rol_bd_lectura', 'public.sincronizar_rol_bd(text)', 'EXECUTE') THEN
    RAISE EXCEPTION 'Solo admin y owner deben ejecutar la sincronización de roles';
  END IF;

  FOR r IN SELECT codigo FROM public.roles WHERE codigo NOT IN ('admin', 'usuario')
  LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = public.nombre_rol_bd(r.codigo)) THEN
      RAISE EXCEPTION 'Falta el rol de base de datos para %', r.codigo;
    END IF;
    IF NOT pg_has_role('signafree_app', public.nombre_rol_bd(r.codigo), 'MEMBER') THEN
      RAISE EXCEPTION 'signafree_app no es miembro de %', public.nombre_rol_bd(r.codigo);
    END IF;
    IF has_table_privilege(public.nombre_rol_bd(r.codigo), 'sesiones_usuario', 'SELECT,INSERT,UPDATE,DELETE')
       AND NOT EXISTS (
         SELECT 1 FROM public.rol_permisos rp
         JOIN public.permisos pe ON pe.id = rp.permiso_id
         JOIN public.roles ro ON ro.id = rp.rol_id
         WHERE ro.codigo = r.codigo AND pe.codigo = 'admin.usuarios.eliminar') THEN
      RAISE EXCEPTION 'El rol % no debería acceder a sesiones_usuario', r.codigo;
    END IF;
  END LOOP;
END
$$;

SELECT rolname, rolsuper, rolcreaterole, rolbypassrls, rolcanlogin
FROM pg_roles
WHERE rolname IN ('signafree_owner', 'signafree_app',
                  'rol_bd_auth', 'rol_bd_usuario', 'rol_bd_admin', 'rol_bd_lectura')
   OR rolname LIKE 'rol\_app\_%'
ORDER BY rolname;

SELECT tablename, rowsecurity
FROM pg_tables
WHERE schemaname = 'public'
ORDER BY tablename;