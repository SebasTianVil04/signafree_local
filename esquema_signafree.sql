--
-- PostgreSQL database dump
--

\restrict SC1zVoBuE0OxVdUAxgEnfqdCxa95trVFNwGMcNbJc2tRwQDslJMQtb6YUM49b8C

-- Dumped from database version 16.15 (Debian 16.15-1.pgdg13+2)
-- Dumped by pg_dump version 16.15 (Debian 16.15-1.pgdg13+2)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: public; Type: SCHEMA; Schema: -; Owner: -
--

-- *not* creating schema, since initdb creates it


--
-- Name: SCHEMA public; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON SCHEMA public IS '';


--
-- Name: tipovideo; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.tipovideo AS ENUM (
    'YOUTUBE',
    'GOOGLE_DRIVE',
    'VIMEO'
);


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: calibraciones_usuario; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.calibraciones_usuario (
    id integer NOT NULL,
    usuario_id integer NOT NULL,
    ajustes_json text NOT NULL,
    fecha_calibracion timestamp with time zone DEFAULT now(),
    activa boolean,
    creado_por_id integer,
    actualizado_por_id integer,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    fecha_actualizacion timestamp with time zone
);


--
-- Name: calibraciones_usuario_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.calibraciones_usuario_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: calibraciones_usuario_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.calibraciones_usuario_id_seq OWNED BY public.calibraciones_usuario.id;


--
-- Name: categorias; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.categorias (
    id integer NOT NULL,
    nombre character varying(100) NOT NULL,
    tipo_id integer NOT NULL,
    modelo_ia_id integer,
    descripcion text,
    icono character varying(255),
    color character varying(20),
    orden integer NOT NULL,
    nivel_requerido integer,
    activa boolean,
    creado_por_id integer,
    actualizado_por_id integer,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    fecha_actualizacion timestamp with time zone
);


--
-- Name: categorias_dataset; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.categorias_dataset (
    id integer NOT NULL,
    categoria_id integer NOT NULL,
    nombre character varying(100) NOT NULL,
    descripcion text,
    activa boolean,
    orden integer,
    creado_por_id integer,
    actualizado_por_id integer,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    fecha_actualizacion timestamp with time zone
);


--
-- Name: categorias_dataset_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.categorias_dataset_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: categorias_dataset_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.categorias_dataset_id_seq OWNED BY public.categorias_dataset.id;


--
-- Name: categorias_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.categorias_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: categorias_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.categorias_id_seq OWNED BY public.categorias.id;


--
-- Name: clases; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.clases (
    id integer NOT NULL,
    leccion_id integer NOT NULL,
    titulo character varying(255) NOT NULL,
    descripcion text,
    contenido_texto text,
    sena character varying(50),
    tipo_video public.tipovideo,
    video_url character varying(500),
    video_id character varying(255),
    video_archivo character varying(255),
    imagen_referencia character varying(500),
    gif_demostracion character varying(500),
    orden integer NOT NULL,
    duracion_estimada integer,
    tips text,
    errores_comunes text,
    requiere_practica boolean,
    intentos_minimos integer,
    precision_minima double precision,
    activa boolean,
    creado_por_id integer,
    actualizado_por_id integer,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    fecha_actualizacion timestamp with time zone
);


--
-- Name: clases_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.clases_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: clases_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.clases_id_seq OWNED BY public.clases.id;


--
-- Name: entrenamientos; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.entrenamientos (
    id integer NOT NULL,
    usuario_id integer NOT NULL,
    nombre_sena character varying(255) NOT NULL,
    descripcion text,
    categoria character varying(100),
    imagen_url character varying(500) NOT NULL,
    puntos_mano json,
    procesado boolean,
    aprobado boolean,
    usado_entrenamiento boolean,
    nombre_archivo character varying(500) NOT NULL,
    "tamaño_archivo" integer,
    fecha_procesado timestamp with time zone,
    fecha_aprobado timestamp with time zone,
    creado_por_id integer,
    actualizado_por_id integer,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    fecha_actualizacion timestamp with time zone
);


--
-- Name: entrenamientos_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.entrenamientos_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: entrenamientos_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.entrenamientos_id_seq OWNED BY public.entrenamientos.id;


--
-- Name: examenes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.examenes (
    id integer NOT NULL,
    titulo character varying(255) NOT NULL,
    descripcion text,
    tipo character varying(50) NOT NULL,
    nivel integer,
    leccion_id integer NOT NULL,
    orden integer NOT NULL,
    clases_requeridas integer NOT NULL,
    requiere_todas_clases boolean,
    tiempo_limite integer,
    puntuacion_minima double precision,
    activo boolean,
    creado_por_id integer,
    actualizado_por_id integer,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    fecha_actualizacion timestamp with time zone
);


--
-- Name: examenes_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.examenes_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: examenes_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.examenes_id_seq OWNED BY public.examenes.id;


--
-- Name: lecciones; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.lecciones (
    id integer NOT NULL,
    categoria_id integer NOT NULL,
    titulo character varying(255) NOT NULL,
    descripcion text,
    sena character varying(100) NOT NULL,
    orden integer NOT NULL,
    nivel_dificultad integer,
    activa boolean,
    bloqueada boolean,
    leccion_previa_id integer,
    puntos_base integer NOT NULL,
    puntos_perfecto integer NOT NULL,
    requiere_examen_nivel boolean,
    numero_examen integer,
    imagen_miniatura character varying(500),
    color_tema character varying(7),
    creado_por_id integer,
    actualizado_por_id integer,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    fecha_actualizacion timestamp with time zone
);


--
-- Name: lecciones_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.lecciones_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: lecciones_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.lecciones_id_seq OWNED BY public.lecciones.id;


--
-- Name: menu_items; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.menu_items (
    id integer NOT NULL,
    label character varying(100) NOT NULL,
    icon character varying(20),
    ruta character varying(200),
    permiso_codigo character varying(100),
    orden integer,
    activo boolean,
    padre_id integer
);


--
-- Name: menu_items_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.menu_items_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: menu_items_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.menu_items_id_seq OWNED BY public.menu_items.id;


--
-- Name: modelo_video_entrenamiento; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.modelo_video_entrenamiento (
    modelo_id integer NOT NULL,
    video_id integer NOT NULL,
    fecha_asociacion timestamp with time zone DEFAULT now(),
    contribucion_accuracy double precision,
    creado_por_id integer
);


--
-- Name: modelos_ia; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.modelos_ia (
    id integer NOT NULL,
    nombre character varying(255) NOT NULL,
    version character varying(50) NOT NULL,
    descripcion text,
    ruta_archivo character varying(500) NOT NULL,
    ruta_metadatos character varying(500),
    ruta_etiquetas character varying(500),
    accuracy double precision,
    loss double precision,
    "precision" double precision,
    recall double precision,
    f1_score double precision,
    num_clases integer,
    clases_json text,
    total_imagenes integer,
    epocas_entrenamiento integer,
    activo boolean,
    entrenando boolean,
    peso_ensemble double precision,
    tipo_modelo character varying(50),
    hidden_size integer,
    num_layers integer,
    bidirectional boolean,
    num_frames integer,
    arquitectura character varying(100),
    "tamaño_mb" double precision,
    parametros integer,
    origen character varying(50),
    fecha_entrenamiento timestamp with time zone,
    fecha_activacion timestamp with time zone,
    creado_por_id integer,
    actualizado_por_id integer,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    fecha_actualizacion timestamp with time zone
);


--
-- Name: modelos_ia_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.modelos_ia_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: modelos_ia_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.modelos_ia_id_seq OWNED BY public.modelos_ia.id;


--
-- Name: permisos; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.permisos (
    id integer NOT NULL,
    codigo character varying(100) NOT NULL,
    modulo character varying(50) NOT NULL,
    descripcion character varying(255) NOT NULL,
    creado_en timestamp with time zone DEFAULT now()
);


--
-- Name: permisos_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.permisos_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: permisos_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.permisos_id_seq OWNED BY public.permisos.id;


--
-- Name: practicas; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.practicas (
    id integer NOT NULL,
    usuario_id integer NOT NULL,
    leccion_id integer NOT NULL,
    "precision" double precision NOT NULL,
    puntos_ganados integer NOT NULL,
    tiempo_empleado integer,
    sena_esperada character varying(100) NOT NULL,
    sena_detectada character varying(100),
    confianza double precision,
    puntos_mano_detectados json,
    imagen_capturada character varying(500),
    feedback character varying(50),
    fecha_practica timestamp with time zone DEFAULT now(),
    creado_por_id integer,
    actualizado_por_id integer,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    fecha_actualizacion timestamp with time zone
);


--
-- Name: practicas_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.practicas_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: practicas_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.practicas_id_seq OWNED BY public.practicas.id;


--
-- Name: preguntas_examen; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.preguntas_examen (
    id integer NOT NULL,
    examen_id integer NOT NULL,
    leccion_id integer,
    pregunta text NOT NULL,
    tipo_pregunta character varying(50) NOT NULL,
    sena_esperada character varying(255),
    imagen_sena character varying(500),
    opciones json,
    respuesta_correcta character varying(10),
    puntos integer,
    orden integer NOT NULL,
    creado_por_id integer,
    actualizado_por_id integer,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    fecha_actualizacion timestamp with time zone
);


--
-- Name: preguntas_examen_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.preguntas_examen_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: preguntas_examen_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.preguntas_examen_id_seq OWNED BY public.preguntas_examen.id;


--
-- Name: progreso_clases; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.progreso_clases (
    id integer NOT NULL,
    usuario_id integer NOT NULL,
    clase_id integer NOT NULL,
    vista boolean,
    completada boolean,
    aprobada boolean,
    intentos_realizados integer,
    intentos_exitosos integer,
    mejor_precision double precision,
    ultima_precision double precision,
    precision_promedio double precision,
    puntos_ganados integer,
    xp_ganado integer,
    tiempo_total_practica integer,
    fecha_primera_vista timestamp with time zone,
    fecha_completada timestamp with time zone,
    fecha_mejor_precision timestamp with time zone,
    ultima_practica timestamp with time zone,
    creado_por_id integer,
    actualizado_por_id integer,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    fecha_actualizacion timestamp with time zone
);


--
-- Name: progreso_clases_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.progreso_clases_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: progreso_clases_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.progreso_clases_id_seq OWNED BY public.progreso_clases.id;


--
-- Name: progreso_lecciones; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.progreso_lecciones (
    id integer NOT NULL,
    usuario_id integer NOT NULL,
    leccion_id integer NOT NULL,
    desbloqueada boolean,
    bloqueada boolean,
    iniciada boolean,
    completada boolean,
    total_clases integer,
    clases_completadas integer,
    clases_aprobadas integer,
    clases_vistas integer,
    mejor_precision double precision,
    precision_promedio double precision,
    total_intentos integer,
    intentos_exitosos integer,
    total_puntos integer,
    xp_total integer,
    puntos_bonificacion_completa integer,
    xp_bonificacion_completa integer,
    puntos_maximos_posibles integer,
    estrellas integer,
    estrella_dorada boolean,
    tiempo_total_minutos integer,
    tiempo_promedio_clase_minutos integer,
    examenes_disponibles integer,
    examenes_completados integer,
    examenes_aprobados integer,
    mejor_calificacion_examen double precision,
    racha_dias_consecutivos integer,
    dias_activos integer,
    porcentaje_completado double precision,
    porcentaje_precision character varying(10),
    tasa_exito_general double precision,
    eficiencia_puntos double precision,
    nivel_dominio_leccion character varying(50),
    tiene_estrella_dorada boolean,
    dias_desde_ultima_actividad integer,
    fecha_desbloqueo timestamp with time zone,
    fecha_inicio timestamp with time zone,
    fecha_completada timestamp with time zone,
    ultima_practica timestamp with time zone,
    creado_por_id integer,
    actualizado_por_id integer,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    fecha_actualizacion timestamp with time zone
);


--
-- Name: progreso_lecciones_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.progreso_lecciones_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: progreso_lecciones_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.progreso_lecciones_id_seq OWNED BY public.progreso_lecciones.id;


--
-- Name: resultados_examenes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.resultados_examenes (
    id integer NOT NULL,
    usuario_id integer NOT NULL,
    examen_id integer NOT NULL,
    puntuacion_obtenida double precision NOT NULL,
    puntuacion_maxima double precision NOT NULL,
    porcentaje double precision NOT NULL,
    aprobado boolean NOT NULL,
    tiempo_empleado integer,
    respuestas json,
    fecha_inicio timestamp with time zone NOT NULL,
    fecha_finalizacion timestamp with time zone NOT NULL,
    creado_por_id integer,
    actualizado_por_id integer,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    fecha_actualizacion timestamp with time zone
);


--
-- Name: resultados_examenes_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.resultados_examenes_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: resultados_examenes_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.resultados_examenes_id_seq OWNED BY public.resultados_examenes.id;


--
-- Name: rol_permisos; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.rol_permisos (
    rol_id integer NOT NULL,
    permiso_id integer NOT NULL
);


--
-- Name: roles; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.roles (
    id integer NOT NULL,
    codigo character varying(50) NOT NULL,
    nombre character varying(100) NOT NULL,
    descripcion text,
    es_sistema boolean NOT NULL,
    activo boolean NOT NULL,
    creado_en timestamp with time zone DEFAULT now(),
    actualizado_en timestamp with time zone DEFAULT now()
);


--
-- Name: roles_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.roles_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: roles_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.roles_id_seq OWNED BY public.roles.id;


--
-- Name: senas_categoria; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.senas_categoria (
    id integer NOT NULL,
    categoria_id integer NOT NULL,
    nombre character varying(100) NOT NULL,
    orden integer NOT NULL,
    archivo_referencia character varying(500),
    tipo_referencia character varying(10),
    activa boolean,
    creado_por_id integer,
    actualizado_por_id integer,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    fecha_actualizacion timestamp with time zone
);


--
-- Name: senas_categoria_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.senas_categoria_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: senas_categoria_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.senas_categoria_id_seq OWNED BY public.senas_categoria.id;


--
-- Name: sesiones_estudio; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sesiones_estudio (
    id integer NOT NULL,
    usuario_id integer NOT NULL,
    clase_id integer,
    leccion_id integer,
    tipo_sesion character varying(50) NOT NULL,
    fecha_inicio timestamp with time zone NOT NULL,
    fecha_fin timestamp with time zone,
    duracion_segundos integer,
    dispositivo character varying(255),
    user_agent text,
    creado_por_id integer,
    actualizado_por_id integer,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    fecha_actualizacion timestamp with time zone
);


--
-- Name: sesiones_estudio_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.sesiones_estudio_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: sesiones_estudio_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.sesiones_estudio_id_seq OWNED BY public.sesiones_estudio.id;


--
-- Name: sesiones_usuario; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sesiones_usuario (
    id integer NOT NULL,
    usuario_id integer NOT NULL,
    refresh_hash character varying(64) NOT NULL,
    refresh_hash_anterior character varying(64),
    rotada_en timestamp with time zone,
    creada_en timestamp with time zone NOT NULL,
    ultimo_uso timestamp with time zone NOT NULL,
    expira_en timestamp with time zone NOT NULL,
    expira_absoluta_en timestamp with time zone NOT NULL,
    revocada boolean NOT NULL,
    revocada_en timestamp with time zone,
    revocada_motivo character varying(50),
    ip character varying(45),
    user_agent character varying(255)
);


--
-- Name: sesiones_usuario_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.sesiones_usuario_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: sesiones_usuario_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.sesiones_usuario_id_seq OWNED BY public.sesiones_usuario.id;


--
-- Name: tipos_categoria; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.tipos_categoria (
    id integer NOT NULL,
    valor character varying(50) NOT NULL,
    etiqueta character varying(100) NOT NULL,
    icono character varying(20) NOT NULL,
    color character varying(20) NOT NULL,
    activo boolean,
    creado_por_id integer,
    actualizado_por_id integer,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    fecha_actualizacion timestamp with time zone
);


--
-- Name: tipos_categoria_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.tipos_categoria_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: tipos_categoria_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.tipos_categoria_id_seq OWNED BY public.tipos_categoria.id;


--
-- Name: tokens_recuperacion; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.tokens_recuperacion (
    id integer NOT NULL,
    token character varying NOT NULL,
    usuario_email character varying NOT NULL,
    usado boolean,
    fecha_expiracion timestamp with time zone NOT NULL,
    creado_por_id integer,
    actualizado_por_id integer,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    fecha_actualizacion timestamp with time zone
);


--
-- Name: tokens_recuperacion_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.tokens_recuperacion_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: tokens_recuperacion_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.tokens_recuperacion_id_seq OWNED BY public.tokens_recuperacion.id;


--
-- Name: usuarios; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.usuarios (
    id integer NOT NULL,
    rol_id integer NOT NULL,
    nombre_usuario character varying(30) NOT NULL,
    email character varying(255) NOT NULL,
    password_hash character varying(512) NOT NULL,
    activo boolean,
    verificado boolean,
    creado_por_id integer,
    actualizado_por_id integer,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    fecha_actualizacion timestamp with time zone
);


--
-- Name: usuarios_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.usuarios_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: usuarios_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.usuarios_id_seq OWNED BY public.usuarios.id;


--
-- Name: videos_dataset; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.videos_dataset (
    id integer NOT NULL,
    categoria_id integer NOT NULL,
    usuario_id integer,
    sena character varying(50) NOT NULL,
    ruta_video character varying(500),
    drive_file_id character varying(200),
    drive_url character varying(500),
    duracion_segundos double precision,
    fps double precision,
    resolucion character varying(100),
    "tamaño_bytes" integer,
    formato character varying(10),
    mano_detectada character varying(20),
    notas text,
    procesado boolean,
    aprobado boolean,
    rechazado boolean,
    usado_entrenamiento boolean,
    frames_extraidos integer,
    calidad_promedio double precision,
    fecha_subida timestamp with time zone DEFAULT now(),
    fecha_procesado timestamp with time zone,
    fecha_aprobado timestamp with time zone,
    fecha_rechazado timestamp with time zone,
    creado_por_id integer,
    actualizado_por_id integer,
    fecha_creacion timestamp with time zone DEFAULT now() NOT NULL,
    fecha_actualizacion timestamp with time zone
);


--
-- Name: videos_dataset_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.videos_dataset_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: videos_dataset_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.videos_dataset_id_seq OWNED BY public.videos_dataset.id;


--
-- Name: calibraciones_usuario id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.calibraciones_usuario ALTER COLUMN id SET DEFAULT nextval('public.calibraciones_usuario_id_seq'::regclass);


--
-- Name: categorias id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.categorias ALTER COLUMN id SET DEFAULT nextval('public.categorias_id_seq'::regclass);


--
-- Name: categorias_dataset id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.categorias_dataset ALTER COLUMN id SET DEFAULT nextval('public.categorias_dataset_id_seq'::regclass);


--
-- Name: clases id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.clases ALTER COLUMN id SET DEFAULT nextval('public.clases_id_seq'::regclass);


--
-- Name: entrenamientos id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.entrenamientos ALTER COLUMN id SET DEFAULT nextval('public.entrenamientos_id_seq'::regclass);


--
-- Name: examenes id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.examenes ALTER COLUMN id SET DEFAULT nextval('public.examenes_id_seq'::regclass);


--
-- Name: lecciones id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lecciones ALTER COLUMN id SET DEFAULT nextval('public.lecciones_id_seq'::regclass);


--
-- Name: menu_items id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.menu_items ALTER COLUMN id SET DEFAULT nextval('public.menu_items_id_seq'::regclass);


--
-- Name: modelos_ia id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.modelos_ia ALTER COLUMN id SET DEFAULT nextval('public.modelos_ia_id_seq'::regclass);


--
-- Name: permisos id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.permisos ALTER COLUMN id SET DEFAULT nextval('public.permisos_id_seq'::regclass);


--
-- Name: practicas id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.practicas ALTER COLUMN id SET DEFAULT nextval('public.practicas_id_seq'::regclass);


--
-- Name: preguntas_examen id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.preguntas_examen ALTER COLUMN id SET DEFAULT nextval('public.preguntas_examen_id_seq'::regclass);


--
-- Name: progreso_clases id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.progreso_clases ALTER COLUMN id SET DEFAULT nextval('public.progreso_clases_id_seq'::regclass);


--
-- Name: progreso_lecciones id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.progreso_lecciones ALTER COLUMN id SET DEFAULT nextval('public.progreso_lecciones_id_seq'::regclass);


--
-- Name: resultados_examenes id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.resultados_examenes ALTER COLUMN id SET DEFAULT nextval('public.resultados_examenes_id_seq'::regclass);


--
-- Name: roles id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.roles ALTER COLUMN id SET DEFAULT nextval('public.roles_id_seq'::regclass);


--
-- Name: senas_categoria id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.senas_categoria ALTER COLUMN id SET DEFAULT nextval('public.senas_categoria_id_seq'::regclass);


--
-- Name: sesiones_estudio id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sesiones_estudio ALTER COLUMN id SET DEFAULT nextval('public.sesiones_estudio_id_seq'::regclass);


--
-- Name: sesiones_usuario id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sesiones_usuario ALTER COLUMN id SET DEFAULT nextval('public.sesiones_usuario_id_seq'::regclass);


--
-- Name: tipos_categoria id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tipos_categoria ALTER COLUMN id SET DEFAULT nextval('public.tipos_categoria_id_seq'::regclass);


--
-- Name: tokens_recuperacion id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tokens_recuperacion ALTER COLUMN id SET DEFAULT nextval('public.tokens_recuperacion_id_seq'::regclass);


--
-- Name: usuarios id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.usuarios ALTER COLUMN id SET DEFAULT nextval('public.usuarios_id_seq'::regclass);


--
-- Name: videos_dataset id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.videos_dataset ALTER COLUMN id SET DEFAULT nextval('public.videos_dataset_id_seq'::regclass);


--
-- Name: calibraciones_usuario calibraciones_usuario_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.calibraciones_usuario
    ADD CONSTRAINT calibraciones_usuario_pkey PRIMARY KEY (id);


--
-- Name: categorias_dataset categorias_dataset_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.categorias_dataset
    ADD CONSTRAINT categorias_dataset_pkey PRIMARY KEY (id);


--
-- Name: categorias categorias_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.categorias
    ADD CONSTRAINT categorias_pkey PRIMARY KEY (id);


--
-- Name: clases clases_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.clases
    ADD CONSTRAINT clases_pkey PRIMARY KEY (id);


--
-- Name: entrenamientos entrenamientos_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.entrenamientos
    ADD CONSTRAINT entrenamientos_pkey PRIMARY KEY (id);


--
-- Name: examenes examenes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.examenes
    ADD CONSTRAINT examenes_pkey PRIMARY KEY (id);


--
-- Name: lecciones lecciones_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lecciones
    ADD CONSTRAINT lecciones_pkey PRIMARY KEY (id);


--
-- Name: menu_items menu_items_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.menu_items
    ADD CONSTRAINT menu_items_pkey PRIMARY KEY (id);


--
-- Name: modelo_video_entrenamiento modelo_video_entrenamiento_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.modelo_video_entrenamiento
    ADD CONSTRAINT modelo_video_entrenamiento_pkey PRIMARY KEY (modelo_id, video_id);


--
-- Name: modelos_ia modelos_ia_nombre_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.modelos_ia
    ADD CONSTRAINT modelos_ia_nombre_key UNIQUE (nombre);


--
-- Name: modelos_ia modelos_ia_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.modelos_ia
    ADD CONSTRAINT modelos_ia_pkey PRIMARY KEY (id);


--
-- Name: permisos permisos_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.permisos
    ADD CONSTRAINT permisos_pkey PRIMARY KEY (id);


--
-- Name: practicas practicas_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.practicas
    ADD CONSTRAINT practicas_pkey PRIMARY KEY (id);


--
-- Name: preguntas_examen preguntas_examen_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.preguntas_examen
    ADD CONSTRAINT preguntas_examen_pkey PRIMARY KEY (id);


--
-- Name: progreso_clases progreso_clases_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.progreso_clases
    ADD CONSTRAINT progreso_clases_pkey PRIMARY KEY (id);


--
-- Name: progreso_lecciones progreso_lecciones_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.progreso_lecciones
    ADD CONSTRAINT progreso_lecciones_pkey PRIMARY KEY (id);


--
-- Name: resultados_examenes resultados_examenes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.resultados_examenes
    ADD CONSTRAINT resultados_examenes_pkey PRIMARY KEY (id);


--
-- Name: rol_permisos rol_permisos_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rol_permisos
    ADD CONSTRAINT rol_permisos_pkey PRIMARY KEY (rol_id, permiso_id);


--
-- Name: roles roles_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.roles
    ADD CONSTRAINT roles_pkey PRIMARY KEY (id);


--
-- Name: senas_categoria senas_categoria_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.senas_categoria
    ADD CONSTRAINT senas_categoria_pkey PRIMARY KEY (id);


--
-- Name: sesiones_estudio sesiones_estudio_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sesiones_estudio
    ADD CONSTRAINT sesiones_estudio_pkey PRIMARY KEY (id);


--
-- Name: sesiones_usuario sesiones_usuario_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sesiones_usuario
    ADD CONSTRAINT sesiones_usuario_pkey PRIMARY KEY (id);


--
-- Name: tipos_categoria tipos_categoria_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tipos_categoria
    ADD CONSTRAINT tipos_categoria_pkey PRIMARY KEY (id);


--
-- Name: tokens_recuperacion tokens_recuperacion_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tokens_recuperacion
    ADD CONSTRAINT tokens_recuperacion_pkey PRIMARY KEY (id);


--
-- Name: progreso_clases uq_progreso_clase_usuario_clase; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.progreso_clases
    ADD CONSTRAINT uq_progreso_clase_usuario_clase UNIQUE (usuario_id, clase_id);


--
-- Name: progreso_lecciones uq_progreso_leccion_usuario_leccion; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.progreso_lecciones
    ADD CONSTRAINT uq_progreso_leccion_usuario_leccion UNIQUE (usuario_id, leccion_id);


--
-- Name: usuarios usuarios_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.usuarios
    ADD CONSTRAINT usuarios_pkey PRIMARY KEY (id);


--
-- Name: videos_dataset videos_dataset_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.videos_dataset
    ADD CONSTRAINT videos_dataset_pkey PRIMARY KEY (id);


--
-- Name: ix_calibraciones_usuario_activa; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_calibraciones_usuario_activa ON public.calibraciones_usuario USING btree (activa);


--
-- Name: ix_calibraciones_usuario_actualizado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_calibraciones_usuario_actualizado_por_id ON public.calibraciones_usuario USING btree (actualizado_por_id);


--
-- Name: ix_calibraciones_usuario_creado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_calibraciones_usuario_creado_por_id ON public.calibraciones_usuario USING btree (creado_por_id);


--
-- Name: ix_calibraciones_usuario_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_calibraciones_usuario_id ON public.calibraciones_usuario USING btree (id);


--
-- Name: ix_calibraciones_usuario_usuario_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_calibraciones_usuario_usuario_id ON public.calibraciones_usuario USING btree (usuario_id);


--
-- Name: ix_categorias_actualizado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_categorias_actualizado_por_id ON public.categorias USING btree (actualizado_por_id);


--
-- Name: ix_categorias_creado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_categorias_creado_por_id ON public.categorias USING btree (creado_por_id);


--
-- Name: ix_categorias_dataset_activa; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_categorias_dataset_activa ON public.categorias_dataset USING btree (activa);


--
-- Name: ix_categorias_dataset_actualizado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_categorias_dataset_actualizado_por_id ON public.categorias_dataset USING btree (actualizado_por_id);


--
-- Name: ix_categorias_dataset_categoria_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_categorias_dataset_categoria_id ON public.categorias_dataset USING btree (categoria_id);


--
-- Name: ix_categorias_dataset_creado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_categorias_dataset_creado_por_id ON public.categorias_dataset USING btree (creado_por_id);


--
-- Name: ix_categorias_dataset_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_categorias_dataset_id ON public.categorias_dataset USING btree (id);


--
-- Name: ix_categorias_dataset_nombre; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_categorias_dataset_nombre ON public.categorias_dataset USING btree (nombre);


--
-- Name: ix_categorias_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_categorias_id ON public.categorias USING btree (id);


--
-- Name: ix_categorias_modelo_ia_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_categorias_modelo_ia_id ON public.categorias USING btree (modelo_ia_id);


--
-- Name: ix_categorias_nombre; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_categorias_nombre ON public.categorias USING btree (nombre);


--
-- Name: ix_categorias_tipo_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_categorias_tipo_id ON public.categorias USING btree (tipo_id);


--
-- Name: ix_clases_actualizado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_clases_actualizado_por_id ON public.clases USING btree (actualizado_por_id);


--
-- Name: ix_clases_creado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_clases_creado_por_id ON public.clases USING btree (creado_por_id);


--
-- Name: ix_clases_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_clases_id ON public.clases USING btree (id);


--
-- Name: ix_clases_leccion_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_clases_leccion_id ON public.clases USING btree (leccion_id);


--
-- Name: ix_clases_leccion_orden; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_clases_leccion_orden ON public.clases USING btree (leccion_id, orden);


--
-- Name: ix_entrenamientos_actualizado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_entrenamientos_actualizado_por_id ON public.entrenamientos USING btree (actualizado_por_id);


--
-- Name: ix_entrenamientos_creado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_entrenamientos_creado_por_id ON public.entrenamientos USING btree (creado_por_id);


--
-- Name: ix_entrenamientos_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_entrenamientos_id ON public.entrenamientos USING btree (id);


--
-- Name: ix_examenes_actualizado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_examenes_actualizado_por_id ON public.examenes USING btree (actualizado_por_id);


--
-- Name: ix_examenes_creado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_examenes_creado_por_id ON public.examenes USING btree (creado_por_id);


--
-- Name: ix_examenes_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_examenes_id ON public.examenes USING btree (id);


--
-- Name: ix_lecciones_actualizado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_lecciones_actualizado_por_id ON public.lecciones USING btree (actualizado_por_id);


--
-- Name: ix_lecciones_creado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_lecciones_creado_por_id ON public.lecciones USING btree (creado_por_id);


--
-- Name: ix_lecciones_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_lecciones_id ON public.lecciones USING btree (id);


--
-- Name: ix_menu_items_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_menu_items_id ON public.menu_items USING btree (id);


--
-- Name: ix_menu_items_padre_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_menu_items_padre_id ON public.menu_items USING btree (padre_id);


--
-- Name: ix_modelos_ia_actualizado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_modelos_ia_actualizado_por_id ON public.modelos_ia USING btree (actualizado_por_id);


--
-- Name: ix_modelos_ia_creado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_modelos_ia_creado_por_id ON public.modelos_ia USING btree (creado_por_id);


--
-- Name: ix_modelos_ia_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_modelos_ia_id ON public.modelos_ia USING btree (id);


--
-- Name: ix_permisos_codigo; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_permisos_codigo ON public.permisos USING btree (codigo);


--
-- Name: ix_permisos_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_permisos_id ON public.permisos USING btree (id);


--
-- Name: ix_permisos_modulo; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_permisos_modulo ON public.permisos USING btree (modulo);


--
-- Name: ix_practicas_actualizado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_practicas_actualizado_por_id ON public.practicas USING btree (actualizado_por_id);


--
-- Name: ix_practicas_creado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_practicas_creado_por_id ON public.practicas USING btree (creado_por_id);


--
-- Name: ix_practicas_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_practicas_id ON public.practicas USING btree (id);


--
-- Name: ix_preguntas_examen_actualizado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_preguntas_examen_actualizado_por_id ON public.preguntas_examen USING btree (actualizado_por_id);


--
-- Name: ix_preguntas_examen_creado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_preguntas_examen_creado_por_id ON public.preguntas_examen USING btree (creado_por_id);


--
-- Name: ix_preguntas_examen_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_preguntas_examen_id ON public.preguntas_examen USING btree (id);


--
-- Name: ix_progreso_clases_actualizado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_progreso_clases_actualizado_por_id ON public.progreso_clases USING btree (actualizado_por_id);


--
-- Name: ix_progreso_clases_clase_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_progreso_clases_clase_id ON public.progreso_clases USING btree (clase_id);


--
-- Name: ix_progreso_clases_creado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_progreso_clases_creado_por_id ON public.progreso_clases USING btree (creado_por_id);


--
-- Name: ix_progreso_clases_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_progreso_clases_id ON public.progreso_clases USING btree (id);


--
-- Name: ix_progreso_clases_usuario_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_progreso_clases_usuario_id ON public.progreso_clases USING btree (usuario_id);


--
-- Name: ix_progreso_lecciones_actualizado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_progreso_lecciones_actualizado_por_id ON public.progreso_lecciones USING btree (actualizado_por_id);


--
-- Name: ix_progreso_lecciones_creado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_progreso_lecciones_creado_por_id ON public.progreso_lecciones USING btree (creado_por_id);


--
-- Name: ix_progreso_lecciones_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_progreso_lecciones_id ON public.progreso_lecciones USING btree (id);


--
-- Name: ix_progreso_lecciones_leccion_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_progreso_lecciones_leccion_id ON public.progreso_lecciones USING btree (leccion_id);


--
-- Name: ix_progreso_lecciones_usuario_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_progreso_lecciones_usuario_id ON public.progreso_lecciones USING btree (usuario_id);


--
-- Name: ix_resultados_examenes_actualizado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_resultados_examenes_actualizado_por_id ON public.resultados_examenes USING btree (actualizado_por_id);


--
-- Name: ix_resultados_examenes_creado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_resultados_examenes_creado_por_id ON public.resultados_examenes USING btree (creado_por_id);


--
-- Name: ix_resultados_examenes_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_resultados_examenes_id ON public.resultados_examenes USING btree (id);


--
-- Name: ix_roles_codigo; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_roles_codigo ON public.roles USING btree (codigo);


--
-- Name: ix_roles_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_roles_id ON public.roles USING btree (id);


--
-- Name: ix_senas_categoria_actualizado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_senas_categoria_actualizado_por_id ON public.senas_categoria USING btree (actualizado_por_id);


--
-- Name: ix_senas_categoria_categoria_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_senas_categoria_categoria_id ON public.senas_categoria USING btree (categoria_id);


--
-- Name: ix_senas_categoria_creado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_senas_categoria_creado_por_id ON public.senas_categoria USING btree (creado_por_id);


--
-- Name: ix_senas_categoria_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_senas_categoria_id ON public.senas_categoria USING btree (id);


--
-- Name: ix_senas_categoria_nombre; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_senas_categoria_nombre ON public.senas_categoria USING btree (nombre);


--
-- Name: ix_sesiones_estudio_actualizado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sesiones_estudio_actualizado_por_id ON public.sesiones_estudio USING btree (actualizado_por_id);


--
-- Name: ix_sesiones_estudio_creado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sesiones_estudio_creado_por_id ON public.sesiones_estudio USING btree (creado_por_id);


--
-- Name: ix_sesiones_estudio_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sesiones_estudio_id ON public.sesiones_estudio USING btree (id);


--
-- Name: ix_sesiones_usuario_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sesiones_usuario_id ON public.sesiones_usuario USING btree (id);


--
-- Name: ix_sesiones_usuario_refresh_hash; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_sesiones_usuario_refresh_hash ON public.sesiones_usuario USING btree (refresh_hash);


--
-- Name: ix_sesiones_usuario_refresh_hash_anterior; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sesiones_usuario_refresh_hash_anterior ON public.sesiones_usuario USING btree (refresh_hash_anterior);


--
-- Name: ix_sesiones_usuario_revocada; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sesiones_usuario_revocada ON public.sesiones_usuario USING btree (revocada);


--
-- Name: ix_sesiones_usuario_usuario_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sesiones_usuario_usuario_id ON public.sesiones_usuario USING btree (usuario_id);


--
-- Name: ix_tipos_categoria_actualizado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_tipos_categoria_actualizado_por_id ON public.tipos_categoria USING btree (actualizado_por_id);


--
-- Name: ix_tipos_categoria_creado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_tipos_categoria_creado_por_id ON public.tipos_categoria USING btree (creado_por_id);


--
-- Name: ix_tipos_categoria_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_tipos_categoria_id ON public.tipos_categoria USING btree (id);


--
-- Name: ix_tipos_categoria_valor; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_tipos_categoria_valor ON public.tipos_categoria USING btree (valor);


--
-- Name: ix_tokens_recuperacion_actualizado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_tokens_recuperacion_actualizado_por_id ON public.tokens_recuperacion USING btree (actualizado_por_id);


--
-- Name: ix_tokens_recuperacion_creado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_tokens_recuperacion_creado_por_id ON public.tokens_recuperacion USING btree (creado_por_id);


--
-- Name: ix_tokens_recuperacion_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_tokens_recuperacion_id ON public.tokens_recuperacion USING btree (id);


--
-- Name: ix_tokens_recuperacion_token; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_tokens_recuperacion_token ON public.tokens_recuperacion USING btree (token);


--
-- Name: ix_usuarios_actualizado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_usuarios_actualizado_por_id ON public.usuarios USING btree (actualizado_por_id);


--
-- Name: ix_usuarios_creado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_usuarios_creado_por_id ON public.usuarios USING btree (creado_por_id);


--
-- Name: ix_usuarios_email; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_usuarios_email ON public.usuarios USING btree (email);


--
-- Name: ix_usuarios_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_usuarios_id ON public.usuarios USING btree (id);


--
-- Name: ix_usuarios_nombre_usuario; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_usuarios_nombre_usuario ON public.usuarios USING btree (nombre_usuario);


--
-- Name: ix_usuarios_rol_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_usuarios_rol_id ON public.usuarios USING btree (rol_id);


--
-- Name: ix_videos_dataset_actualizado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_videos_dataset_actualizado_por_id ON public.videos_dataset USING btree (actualizado_por_id);


--
-- Name: ix_videos_dataset_aprobado; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_videos_dataset_aprobado ON public.videos_dataset USING btree (aprobado);


--
-- Name: ix_videos_dataset_categoria_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_videos_dataset_categoria_id ON public.videos_dataset USING btree (categoria_id);


--
-- Name: ix_videos_dataset_creado_por_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_videos_dataset_creado_por_id ON public.videos_dataset USING btree (creado_por_id);


--
-- Name: ix_videos_dataset_drive_file_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_videos_dataset_drive_file_id ON public.videos_dataset USING btree (drive_file_id);


--
-- Name: ix_videos_dataset_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_videos_dataset_id ON public.videos_dataset USING btree (id);


--
-- Name: ix_videos_dataset_mano_detectada; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_videos_dataset_mano_detectada ON public.videos_dataset USING btree (mano_detectada);


--
-- Name: ix_videos_dataset_procesado; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_videos_dataset_procesado ON public.videos_dataset USING btree (procesado);


--
-- Name: ix_videos_dataset_rechazado; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_videos_dataset_rechazado ON public.videos_dataset USING btree (rechazado);


--
-- Name: ix_videos_dataset_sena; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_videos_dataset_sena ON public.videos_dataset USING btree (sena);


--
-- Name: ix_videos_dataset_usado_entrenamiento; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_videos_dataset_usado_entrenamiento ON public.videos_dataset USING btree (usado_entrenamiento);


--
-- Name: ix_videos_dataset_usuario_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_videos_dataset_usuario_id ON public.videos_dataset USING btree (usuario_id);


--
-- Name: calibraciones_usuario calibraciones_usuario_actualizado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.calibraciones_usuario
    ADD CONSTRAINT calibraciones_usuario_actualizado_por_id_fkey FOREIGN KEY (actualizado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: calibraciones_usuario calibraciones_usuario_creado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.calibraciones_usuario
    ADD CONSTRAINT calibraciones_usuario_creado_por_id_fkey FOREIGN KEY (creado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: calibraciones_usuario calibraciones_usuario_usuario_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.calibraciones_usuario
    ADD CONSTRAINT calibraciones_usuario_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES public.usuarios(id) ON DELETE CASCADE;


--
-- Name: categorias categorias_actualizado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.categorias
    ADD CONSTRAINT categorias_actualizado_por_id_fkey FOREIGN KEY (actualizado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: categorias categorias_creado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.categorias
    ADD CONSTRAINT categorias_creado_por_id_fkey FOREIGN KEY (creado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: categorias_dataset categorias_dataset_actualizado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.categorias_dataset
    ADD CONSTRAINT categorias_dataset_actualizado_por_id_fkey FOREIGN KEY (actualizado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: categorias_dataset categorias_dataset_categoria_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.categorias_dataset
    ADD CONSTRAINT categorias_dataset_categoria_id_fkey FOREIGN KEY (categoria_id) REFERENCES public.categorias(id) ON DELETE CASCADE;


--
-- Name: categorias_dataset categorias_dataset_creado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.categorias_dataset
    ADD CONSTRAINT categorias_dataset_creado_por_id_fkey FOREIGN KEY (creado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: categorias categorias_modelo_ia_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.categorias
    ADD CONSTRAINT categorias_modelo_ia_id_fkey FOREIGN KEY (modelo_ia_id) REFERENCES public.modelos_ia(id) ON DELETE SET NULL;


--
-- Name: categorias categorias_tipo_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.categorias
    ADD CONSTRAINT categorias_tipo_id_fkey FOREIGN KEY (tipo_id) REFERENCES public.tipos_categoria(id);


--
-- Name: clases clases_actualizado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.clases
    ADD CONSTRAINT clases_actualizado_por_id_fkey FOREIGN KEY (actualizado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: clases clases_creado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.clases
    ADD CONSTRAINT clases_creado_por_id_fkey FOREIGN KEY (creado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: clases clases_leccion_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.clases
    ADD CONSTRAINT clases_leccion_id_fkey FOREIGN KEY (leccion_id) REFERENCES public.lecciones(id);


--
-- Name: entrenamientos entrenamientos_actualizado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.entrenamientos
    ADD CONSTRAINT entrenamientos_actualizado_por_id_fkey FOREIGN KEY (actualizado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: entrenamientos entrenamientos_creado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.entrenamientos
    ADD CONSTRAINT entrenamientos_creado_por_id_fkey FOREIGN KEY (creado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: entrenamientos entrenamientos_usuario_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.entrenamientos
    ADD CONSTRAINT entrenamientos_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES public.usuarios(id);


--
-- Name: examenes examenes_actualizado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.examenes
    ADD CONSTRAINT examenes_actualizado_por_id_fkey FOREIGN KEY (actualizado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: examenes examenes_creado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.examenes
    ADD CONSTRAINT examenes_creado_por_id_fkey FOREIGN KEY (creado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: examenes examenes_leccion_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.examenes
    ADD CONSTRAINT examenes_leccion_id_fkey FOREIGN KEY (leccion_id) REFERENCES public.lecciones(id);


--
-- Name: lecciones lecciones_actualizado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lecciones
    ADD CONSTRAINT lecciones_actualizado_por_id_fkey FOREIGN KEY (actualizado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: lecciones lecciones_categoria_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lecciones
    ADD CONSTRAINT lecciones_categoria_id_fkey FOREIGN KEY (categoria_id) REFERENCES public.categorias(id);


--
-- Name: lecciones lecciones_creado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lecciones
    ADD CONSTRAINT lecciones_creado_por_id_fkey FOREIGN KEY (creado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: lecciones lecciones_leccion_previa_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lecciones
    ADD CONSTRAINT lecciones_leccion_previa_id_fkey FOREIGN KEY (leccion_previa_id) REFERENCES public.lecciones(id);


--
-- Name: menu_items menu_items_padre_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.menu_items
    ADD CONSTRAINT menu_items_padre_id_fkey FOREIGN KEY (padre_id) REFERENCES public.menu_items(id);


--
-- Name: modelo_video_entrenamiento modelo_video_entrenamiento_creado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.modelo_video_entrenamiento
    ADD CONSTRAINT modelo_video_entrenamiento_creado_por_id_fkey FOREIGN KEY (creado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: modelo_video_entrenamiento modelo_video_entrenamiento_modelo_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.modelo_video_entrenamiento
    ADD CONSTRAINT modelo_video_entrenamiento_modelo_id_fkey FOREIGN KEY (modelo_id) REFERENCES public.modelos_ia(id) ON DELETE CASCADE;


--
-- Name: modelo_video_entrenamiento modelo_video_entrenamiento_video_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.modelo_video_entrenamiento
    ADD CONSTRAINT modelo_video_entrenamiento_video_id_fkey FOREIGN KEY (video_id) REFERENCES public.videos_dataset(id) ON DELETE CASCADE;


--
-- Name: modelos_ia modelos_ia_actualizado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.modelos_ia
    ADD CONSTRAINT modelos_ia_actualizado_por_id_fkey FOREIGN KEY (actualizado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: modelos_ia modelos_ia_creado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.modelos_ia
    ADD CONSTRAINT modelos_ia_creado_por_id_fkey FOREIGN KEY (creado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: practicas practicas_actualizado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.practicas
    ADD CONSTRAINT practicas_actualizado_por_id_fkey FOREIGN KEY (actualizado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: practicas practicas_creado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.practicas
    ADD CONSTRAINT practicas_creado_por_id_fkey FOREIGN KEY (creado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: practicas practicas_leccion_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.practicas
    ADD CONSTRAINT practicas_leccion_id_fkey FOREIGN KEY (leccion_id) REFERENCES public.lecciones(id);


--
-- Name: practicas practicas_usuario_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.practicas
    ADD CONSTRAINT practicas_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES public.usuarios(id);


--
-- Name: preguntas_examen preguntas_examen_actualizado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.preguntas_examen
    ADD CONSTRAINT preguntas_examen_actualizado_por_id_fkey FOREIGN KEY (actualizado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: preguntas_examen preguntas_examen_creado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.preguntas_examen
    ADD CONSTRAINT preguntas_examen_creado_por_id_fkey FOREIGN KEY (creado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: preguntas_examen preguntas_examen_examen_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.preguntas_examen
    ADD CONSTRAINT preguntas_examen_examen_id_fkey FOREIGN KEY (examen_id) REFERENCES public.examenes(id);


--
-- Name: preguntas_examen preguntas_examen_leccion_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.preguntas_examen
    ADD CONSTRAINT preguntas_examen_leccion_id_fkey FOREIGN KEY (leccion_id) REFERENCES public.lecciones(id);


--
-- Name: progreso_clases progreso_clases_actualizado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.progreso_clases
    ADD CONSTRAINT progreso_clases_actualizado_por_id_fkey FOREIGN KEY (actualizado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: progreso_clases progreso_clases_clase_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.progreso_clases
    ADD CONSTRAINT progreso_clases_clase_id_fkey FOREIGN KEY (clase_id) REFERENCES public.clases(id);


--
-- Name: progreso_clases progreso_clases_creado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.progreso_clases
    ADD CONSTRAINT progreso_clases_creado_por_id_fkey FOREIGN KEY (creado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: progreso_clases progreso_clases_usuario_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.progreso_clases
    ADD CONSTRAINT progreso_clases_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES public.usuarios(id);


--
-- Name: progreso_lecciones progreso_lecciones_actualizado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.progreso_lecciones
    ADD CONSTRAINT progreso_lecciones_actualizado_por_id_fkey FOREIGN KEY (actualizado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: progreso_lecciones progreso_lecciones_creado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.progreso_lecciones
    ADD CONSTRAINT progreso_lecciones_creado_por_id_fkey FOREIGN KEY (creado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: progreso_lecciones progreso_lecciones_leccion_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.progreso_lecciones
    ADD CONSTRAINT progreso_lecciones_leccion_id_fkey FOREIGN KEY (leccion_id) REFERENCES public.lecciones(id);


--
-- Name: progreso_lecciones progreso_lecciones_usuario_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.progreso_lecciones
    ADD CONSTRAINT progreso_lecciones_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES public.usuarios(id);


--
-- Name: resultados_examenes resultados_examenes_actualizado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.resultados_examenes
    ADD CONSTRAINT resultados_examenes_actualizado_por_id_fkey FOREIGN KEY (actualizado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: resultados_examenes resultados_examenes_creado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.resultados_examenes
    ADD CONSTRAINT resultados_examenes_creado_por_id_fkey FOREIGN KEY (creado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: resultados_examenes resultados_examenes_examen_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.resultados_examenes
    ADD CONSTRAINT resultados_examenes_examen_id_fkey FOREIGN KEY (examen_id) REFERENCES public.examenes(id);


--
-- Name: resultados_examenes resultados_examenes_usuario_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.resultados_examenes
    ADD CONSTRAINT resultados_examenes_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES public.usuarios(id);


--
-- Name: rol_permisos rol_permisos_permiso_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rol_permisos
    ADD CONSTRAINT rol_permisos_permiso_id_fkey FOREIGN KEY (permiso_id) REFERENCES public.permisos(id) ON DELETE CASCADE;


--
-- Name: rol_permisos rol_permisos_rol_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rol_permisos
    ADD CONSTRAINT rol_permisos_rol_id_fkey FOREIGN KEY (rol_id) REFERENCES public.roles(id) ON DELETE CASCADE;


--
-- Name: senas_categoria senas_categoria_actualizado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.senas_categoria
    ADD CONSTRAINT senas_categoria_actualizado_por_id_fkey FOREIGN KEY (actualizado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: senas_categoria senas_categoria_categoria_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.senas_categoria
    ADD CONSTRAINT senas_categoria_categoria_id_fkey FOREIGN KEY (categoria_id) REFERENCES public.categorias(id) ON DELETE CASCADE;


--
-- Name: senas_categoria senas_categoria_creado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.senas_categoria
    ADD CONSTRAINT senas_categoria_creado_por_id_fkey FOREIGN KEY (creado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: sesiones_estudio sesiones_estudio_actualizado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sesiones_estudio
    ADD CONSTRAINT sesiones_estudio_actualizado_por_id_fkey FOREIGN KEY (actualizado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: sesiones_estudio sesiones_estudio_clase_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sesiones_estudio
    ADD CONSTRAINT sesiones_estudio_clase_id_fkey FOREIGN KEY (clase_id) REFERENCES public.clases(id);


--
-- Name: sesiones_estudio sesiones_estudio_creado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sesiones_estudio
    ADD CONSTRAINT sesiones_estudio_creado_por_id_fkey FOREIGN KEY (creado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: sesiones_estudio sesiones_estudio_leccion_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sesiones_estudio
    ADD CONSTRAINT sesiones_estudio_leccion_id_fkey FOREIGN KEY (leccion_id) REFERENCES public.lecciones(id);


--
-- Name: sesiones_estudio sesiones_estudio_usuario_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sesiones_estudio
    ADD CONSTRAINT sesiones_estudio_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES public.usuarios(id);


--
-- Name: sesiones_usuario sesiones_usuario_usuario_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sesiones_usuario
    ADD CONSTRAINT sesiones_usuario_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES public.usuarios(id) ON DELETE CASCADE;


--
-- Name: tipos_categoria tipos_categoria_actualizado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tipos_categoria
    ADD CONSTRAINT tipos_categoria_actualizado_por_id_fkey FOREIGN KEY (actualizado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: tipos_categoria tipos_categoria_creado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tipos_categoria
    ADD CONSTRAINT tipos_categoria_creado_por_id_fkey FOREIGN KEY (creado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: tokens_recuperacion tokens_recuperacion_actualizado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tokens_recuperacion
    ADD CONSTRAINT tokens_recuperacion_actualizado_por_id_fkey FOREIGN KEY (actualizado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: tokens_recuperacion tokens_recuperacion_creado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tokens_recuperacion
    ADD CONSTRAINT tokens_recuperacion_creado_por_id_fkey FOREIGN KEY (creado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: tokens_recuperacion tokens_recuperacion_usuario_email_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tokens_recuperacion
    ADD CONSTRAINT tokens_recuperacion_usuario_email_fkey FOREIGN KEY (usuario_email) REFERENCES public.usuarios(email);


--
-- Name: usuarios usuarios_actualizado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.usuarios
    ADD CONSTRAINT usuarios_actualizado_por_id_fkey FOREIGN KEY (actualizado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: usuarios usuarios_creado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.usuarios
    ADD CONSTRAINT usuarios_creado_por_id_fkey FOREIGN KEY (creado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: usuarios usuarios_rol_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.usuarios
    ADD CONSTRAINT usuarios_rol_id_fkey FOREIGN KEY (rol_id) REFERENCES public.roles(id);


--
-- Name: videos_dataset videos_dataset_actualizado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.videos_dataset
    ADD CONSTRAINT videos_dataset_actualizado_por_id_fkey FOREIGN KEY (actualizado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: videos_dataset videos_dataset_categoria_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.videos_dataset
    ADD CONSTRAINT videos_dataset_categoria_id_fkey FOREIGN KEY (categoria_id) REFERENCES public.categorias_dataset(id) ON DELETE CASCADE;


--
-- Name: videos_dataset videos_dataset_creado_por_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.videos_dataset
    ADD CONSTRAINT videos_dataset_creado_por_id_fkey FOREIGN KEY (creado_por_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- Name: videos_dataset videos_dataset_usuario_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.videos_dataset
    ADD CONSTRAINT videos_dataset_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES public.usuarios(id) ON DELETE SET NULL;


--
-- PostgreSQL database dump complete
--

\unrestrict SC1zVoBuE0OxVdUAxgEnfqdCxa95trVFNwGMcNbJc2tRwQDslJMQtb6YUM49b8C

