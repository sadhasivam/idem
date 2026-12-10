# Using IDEM from Databricks (example only - not run here)

IDEM is a plain Python wheel. Databricks is a consumer, not a dependency. Nothing below has
been deployed. It requires approved Artifactory configuration and secret scopes.

## Install
Cluster library, or notebook-scoped (index URL from your approved Artifactory configuration;
never put credentials in notebooks):

```python
%pip install idem-er==0.1.0 --index-url https://<artifactory-host>/artifactory/api/pypi/<repo>/simple
```

Offline alternative: upload `idem_er-0.1.0-py3-none-any.whl` to an approved volume and
`%pip install /Volumes/<catalog>/<schema>/<volume>/idem_er-0.1.0-py3-none-any.whl`.

## Prepare records with `mapInPandas`-free, row-iterator code
`Tokenizer` cannot be pickled, by design. Build it **inside** the partition function from a
secret that is available on the executors.

```python
from pyspark.sql import Row

KEY_HEX = dbutils.secrets.get(scope="<approved-scope>", key="<dnb-token-key>")  # never print

def prepare_partition(rows):
    from idem import EntityPreparer, PreparationPolicy, Tokenizer
    from idem.contracts import Address, EntityRecord, AddressRole
    from idem.identity import TokenType

    preparer = EntityPreparer(
        tokenizer=Tokenizer(key=bytes.fromhex(KEY_HEX), key_version="dnb-2026-1", namespace="dnb.phase2"),
        policy=PreparationPolicy(tokens=frozenset({TokenType.SOURCE_RECORD, TokenType.ADDRESS, TokenType.ENTITY_ADDRESS})),
    )
    records = (
        EntityRecord(
            address=Address(address_lines=tuple(x for x in (r.street1, r.street2) if x),
                            locality=r.city, administrative_area=r.state,
                            postal_code=r.zip, country_code=r.country),
            organization_name=r.company,
            source_namespace="fedex.shipper",
            source_record_id=r.record_id,
            address_role=AddressRole.ENTITY,
        )
        for r in rows
    )
    for p in preparer.prepare_batch(records):
        yield Row(
            source_record_id=p.source_record_id,
            status=p.status.value,
            address_status=p.address.status.value if p.address else None,
            validation_status=p.address.validation_status.value if p.address else None,
            address_token=(t.value if (t := p.token("address")) else None),
            entity_address_token=(t.value if (t := p.token("entity_address")) else None),
            source_record_token=(t.value if (t := p.token("source_record")) else None),
            key_version="dnb-2026-1",
            rule_ids=list(p.rule_ids),
        )

prepared = spark.table("<input_table>").rdd.mapPartitions(prepare_partition).toDF()
# The caller writes crosswalk/run-history Delta tables. IDEM never sends data to partners.
```

Notes:
* Read `zip` and identifier columns as **strings** so leading zeros survive.
* Closures that capture `KEY_HEX` send the secret to executors. Follow your platform's
  guidance for secret distribution.
* No internal parallelism; Spark partitions provide the parallelism.
