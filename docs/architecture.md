# Architecture

## Level 1 Context
```mermaid
flowchart TB
    user["User<br/>[Person]<br/>Wants to view sensor data"]
    sys["Analytics System<br/>[Software System]<br/>Collects, stores and visualizes IMU data"]
    mqtt["MQTT-Broker<br/>[External System]<br/>Mosquitto"]
    iot["IoT-Device generate data"]

    user -->|"Views visualization"| sys
    mqtt -->|"Subscribes / Receives messages"| sys
    iot -->|"publish"| mqtt

    classDef person fill:#08427b,stroke:#052e56,color:#ffffff
    classDef system fill:#1168bd,stroke:#0b4884,color:#ffffff
    classDef external fill:#999999,stroke:#6b6b6b,color:#ffffff
    class user person
    class sys system
    class mqtt external
    class iot external
```
An IoT sensor generates data through measurements. This data is sent to the software system via an MQTT broker. The data is stored in a database. The user can retrieve the data from the database and have it visualized.

## Level 2 Container
```mermaid
flowchart TB
    subgraph Microcontroller ["Docker Simulation / Microcontroller"]
        iot["IoT-Device<br/>[Container: Python (Simulation) / C (Microcontroller)]<br/>Publishes IMU sensor data & errors"]
    end
    
    subgraph docker1 ["Docker 1"]
        collector["Ingestion Service<br/>[Container: Python]<br/>Subscribes MQTT, handles sensor errors & writes to DB"]
    end

    subgraph docker_mqtt ["Docker MQTT-Brocker"]
        mqtt["MQTT-Broker<br/>[Container: Mosquitto]<br/>Message broker"]
    end

    subgraph docker2 ["Docker 2"]
        db[("Database<br/>[Container: PostgreSQL]<br/>Stores measurements & logs")]
    end

    subgraph docker3 ["Docker 3"]
        api["API / Backend Service<br/>[Container: Python]<br/>Handles user requests"]
        present["Presentation (MPL)<br/>[Container: Python]<br/>Visualizes sensor data"]
    end

    iot -->|"Publish [MQTT]"| mqtt
    mqtt -->|"Messages & Events"| collector
    collector -->|"Insert [SQL]"| db
    db -->|"Query [SQL]"| api
    present -->|"HTTP Request"| api
    api -->|"HTTP Response [JSON]"| present

    classDef container fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef external fill:#999999,stroke:#6b6b6b,color:#ffffff
    class iot,collector,api,present container
    class mqtt,db external
```
This diagram shows the independent runtime units (containers) of the system and how they are distributed across various devices. The IoT device publishes sensor data and error messages to the central Mosquitto broker via the MQTT protocol. The Ingestion Service receives these messages, processes events, and stores the data persistently in the PostgreSQL database. Separately, the API/Backend Service retrieves the stored data as needed to make it available for visualization via HTTP/JSON.


## Level 3 Component

### MQTT Subscriber
```mermaid
flowchart TB
    subgraph Ingestion ["Ingestion Service [Container: Python]"]
        config["Config<br/>[Component]<br/>Reads configuration"]
        subscriber["MQTT Subscriber<br/>[Component]<br/>Subscribes to MQTT topic & receives payloads"]
        handler["Event Handler<br/>[Component]<br/>Catches sensor errors & processes events"]
        store["DatabaseStore<br/>[Component]<br/>Persists measurements & logs"]
    end

    
    subscriber --> handler
    mqtt["MQTT-Broker<br/>[External System]"] -->|"Messages & Errors"| subscriber
    handler --> store
    store -->|"SQL Insert"| db[("Database<br/>[PostgreSQL]")]
    config -.->|"Settings"| subscriber
    config -.->|"Settings"| store

    classDef container fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef component fill:#85bbf0,stroke:#5d82a8,color:#000000
    classDef external fill:#999999,stroke:#6b6b6b,color:#ffffff
    class subscriber,handler,store,config component
    class mqtt,db external
```
The application is a subscriber to the MQTT broker. The data is checked for error messages and stored in the database.

### Backend Handler
```mermaid
flowchart TB
    subgraph ApiService ["API / Backend Service [Container: Python]"]
        router["HTTP Server / Router<br/>[Component]<br/>Receives HTTP requests"]
        retriever["Data Retriever<br/>[Component]<br/>Queries and prepares data"]
        present["Presentation (MPL)<br/>[External / Client]"] -->|"HTTP Request"| router
    end

    
    router --> retriever
    retriever -->|"SQL Query"| db[("Database<br/>[PostgreSQL]")]
    db -->|"Raw Data"| retriever
    retriever -->|"HTTP Response [JSON]"| present

    classDef container fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef component fill:#85bbf0,stroke:#5d82a8,color:#000000
    classDef external fill:#999999,stroke:#6b6b6b,color:#ffffff
    class router,retriever component
    class db,present external
```
The data is retrieved from the database upon a user's request. The data is then formatted for visualization and displayed to the user.

## Level 4 Code

- Database Etnity Relationship can be found [here](DB_structure.md)
- MQTT messages and topicscan be found [here](API/MQTT/MQTT_API-Specification.md)

## Dynamic view
```mermaid
sequenceDiagram
    autonumber
    participant IoT as IoT-Device
    participant MQTT as MQTT-Broker
    participant Client as Python Client
    participant DB as PostgreSQL Database
    participant backend as Python backend
    participant MPL as Presentation (MPL)

    IoT->>MQTT: Publish sensor payload (xxx, yyy, zzz...)
    MQTT->>Client: Forward MQTT message
    Client->>DB: Insert measurement (SQL API)
    Note over Client,DB: Data is safely stored over time
    MPL->>backend: HTTP Request for data
    backend->>DB: Query measurements
    DB-->>backend: Return raw data
    backend-->>MPL: HTTP Response (JSON)
    MPL->Render: Render chart for user
```
