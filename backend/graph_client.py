import os
import re
from neo4j import GraphDatabase

FORBIDDEN_KEYWORDS = re.compile(
    r"\b(CREATE|MERGE|DELETE|SET|REMOVE|DROP|DETACH|CALL)\b", re.IGNORECASE
)

GRAPH_SCHEMA = """
Node labels and their properties:
  (:Assembly {name})
  (:Part {name, material})
  (:Standard {name, type})

Relationship types:
  (:Assembly)-[:CONTAINS {quantity}]->(:Part)
  (:Part)-[:CONFORMS_TO]->(:Standard)
  (:Part)-[:CONNECTS_TO]->(:Part)
"""


class GraphClient:
    def __init__(self):
        uri = os.getenv("NEO4J_URI", "bolt://localhost:7687")
        user = os.getenv("NEO4J_USER", "neo4j")
        password = os.getenv("NEO4J_PASSWORD")
        if not password:
            raise ValueError("Error: NEO4J_PASSWORD not found in .env file")
        self.driver = GraphDatabase.driver(uri, auth=(user, password))

    def close(self):
        self.driver.close()

    def sync_assembly_to_graph(self, assembly_json, assembly_name):
        instances = assembly_json.get("rootAssembly", {}).get("instances", [])
        with self.driver.session() as session:
            session.execute_write(self._merge_assembly, assembly_name)
            for inst in instances:
                if inst.get("type") != "Part" or inst.get("suppressed"):
                    continue
                session.execute_write(self._merge_part, assembly_name, inst)
        return len(instances)

    @staticmethod
    def _merge_assembly(tx, assembly_name):
        tx.run("MERGE (a:Assembly {name: $name})", name=assembly_name)

    @staticmethod
    def _merge_part(tx, assembly_name, inst):
        # Onshape names repeated instances "20 - Stripper Plate <3>" — strip the
        # <N> suffix so all instances of the same part collapse onto one node,
        # and count repeats on the relationship instead (see Day 4: quantity
        # belongs on CONTAINS, not on the Part itself).
        part_name = inst["name"].split(" <")[0].strip()
        tx.run(
            """
            MATCH (a:Assembly {name: $assembly_name})
            MERGE (p:Part {name: $part_name})
            MERGE (a)-[r:CONTAINS]->(p)
            ON CREATE SET r.quantity = 1
            ON MATCH SET r.quantity = coalesce(r.quantity, 0) + 1
            """,
            assembly_name=assembly_name,
            part_name=part_name,
        )

    def get_part_names(self, assembly_name):
        query = """
        MATCH (a:Assembly {name: $assembly_name})-[:CONTAINS]->(p:Part)
        RETURN p.name AS name
        """
        with self.driver.session() as session:
            return session.execute_read(
                lambda tx: [r["name"] for r in tx.run(query, assembly_name=assembly_name)]
            )

    def get_part_context(self, part_name):
        query = """
        MATCH (p:Part {name: $part_name})
        OPTIONAL MATCH (p)-[:CONFORMS_TO]->(s:Standard)
        RETURN p.material AS material, collect(s.name) AS standards
        """
        with self.driver.session() as session:
            record = session.execute_read(
                lambda tx: tx.run(query, part_name=part_name).single()
            )
        if not record:
            return {"material": None, "standards": []}
        return {"material": record["material"], "standards": [s for s in record["standards"] if s]}

    def get_data_completeness(self, assembly_name):
        """Direction 2: which parts are missing engineering data (material
        and/or a recorded standard). Pure structural query, no LLM needed."""
        query = """
        MATCH (a:Assembly {name: $assembly_name})-[:CONTAINS]->(p:Part)
        OPTIONAL MATCH (p)-[:CONFORMS_TO]->(s:Standard)
        RETURN p.name AS name, p.material AS material, collect(s.name) AS standards
        """
        with self.driver.session() as session:
            records = session.execute_read(
                lambda tx: list(tx.run(query, assembly_name=assembly_name))
            )
        parts = [
            {"name": r["name"], "material": r["material"], "standards": [s for s in r["standards"] if s]}
            for r in records
        ]
        return {
            "total_parts": len(parts),
            "missing_material": [p["name"] for p in parts if not p["material"]],
            "missing_standards": [p["name"] for p in parts if not p["standards"]],
            "complete": [p["name"] for p in parts if p["material"] and p["standards"]],
        }

    def get_standard_names(self, assembly_name):
        query = """
        MATCH (:Assembly {name: $assembly_name})-[:CONTAINS]->(:Part)-[:CONFORMS_TO]->(s:Standard)
        RETURN DISTINCT s.name AS name
        """
        with self.driver.session() as session:
            return session.execute_read(
                lambda tx: [r["name"] for r in tx.run(query, assembly_name=assembly_name)]
            )

    def get_standard_impact(self, standard_name):
        """Direction 1: engineering-change impact — which parts directly
        conform to this standard, plus any parts physically connected to
        those (CONNECTS_TO), which may need re-checking even though they
        don't carry the standard themselves."""
        query = """
        MATCH (p:Part)-[:CONFORMS_TO]->(s:Standard {name: $standard_name})
        OPTIONAL MATCH (p)-[:CONNECTS_TO]-(connected:Part)
        RETURN p.name AS part, p.material AS material,
               collect(DISTINCT connected.name) AS connected_parts
        """
        with self.driver.session() as session:
            records = session.execute_read(
                lambda tx: list(tx.run(query, standard_name=standard_name))
            )
        return [
            {
                "part": r["part"],
                "material": r["material"],
                "connected_parts": [c for c in r["connected_parts"] if c],
            }
            for r in records
        ]

    def run_read_only_query(self, cypher):
        if FORBIDDEN_KEYWORDS.search(cypher):
            raise ValueError(
                "Generated query contains a write/delete keyword and was blocked."
            )
        with self.driver.session() as session:
            result = session.execute_read(lambda tx: list(tx.run(cypher)))
            return [record.data() for record in result]
