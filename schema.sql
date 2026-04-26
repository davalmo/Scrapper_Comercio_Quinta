CREATE DATABASE IF NOT EXISTS quinta_avenida
    CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE quinta_avenida;

CREATE TABLE IF NOT EXISTS comercio (
    id INT AUTO_INCREMENT PRIMARY KEY,
    osm_type VARCHAR(16) NOT NULL,
    osm_id BIGINT NOT NULL,
    nombre VARCHAR(255) NOT NULL,
    categoria VARCHAR(64),
    subcategoria VARCHAR(64),
    direccion_osm VARCHAR(512),
    direccion_validada VARCHAR(512),
    latitud DECIMAL(10, 7) NOT NULL,
    longitud DECIMAL(10, 7) NOT NULL,
    telefono VARCHAR(64),
    sitio_web VARCHAR(512),
    horario TEXT,
    url_google_maps VARCHAR(512),
    url_foursquare VARCHAR(512),
    url_openstreetmap VARCHAR(512),
    fuente VARCHAR(20) DEFAULT 'osm',
    rating DECIMAL(3, 1) NULL,
    total_resenas INT NULL,
    gmaps_id VARCHAR(128) NULL,
    fecha_actualizacion TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uniq_osm (osm_type, osm_id),
    INDEX idx_categoria (categoria),
    INDEX idx_coords (latitud, longitud),
    INDEX idx_fuente (fuente)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS resena (
    id INT AUTO_INCREMENT PRIMARY KEY,
    comercio_id INT NOT NULL,
    fuente VARCHAR(32),
    autor VARCHAR(255),
    autor_foto_url VARCHAR(512),
    autor_total_resenas INT,
    autor_local_guide_nivel TINYINT,
    rating TINYINT,
    texto TEXT,
    idioma VARCHAR(8),
    fecha_resena TIMESTAMP NULL,
    fecha_extraccion TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (comercio_id) REFERENCES comercio(id) ON DELETE CASCADE,
    INDEX idx_comercio (comercio_id),
    INDEX idx_fuente (fuente)
) ENGINE=InnoDB;
