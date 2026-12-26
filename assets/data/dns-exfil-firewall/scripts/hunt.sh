#!/usr/bin/env bash
# hunt.sh <start epoch> <end epoch>: from the query log, which parent domain was asked for the most DIFFERENT names? Only this lab's server is read.
# Parent = last two labels, so names under co.kr and the like need a longer pattern. count_distinct is an estimate for large sets.
. "$(dirname "$0")/env.sh"
Q='filter srcids.instance = "'$CLOSED'" | parse query_name /(?<parent>[^.]+\.[^.]+)\.$/ | stats count_distinct(query_name) as names, count(*) as lookups by parent | sort names desc | limit 10'
id=$(aws logs start-query --log-group-name "/$P/dns" --start-time "$1" --end-time "$2" --query-string "$Q" --query queryId --output text)
until [ "$(aws logs get-query-results --query-id "$id" --query status --output text)" = Complete ]; do sleep 2; done
aws logs get-query-results --query-id "$id" --output json | python3 -c 'import json,sys
print("names\tlookups\tparent")
for r in json.load(sys.stdin)["results"]: d={x["field"]:x["value"] for x in r}; print(d["names"],d["lookups"],d["parent"],sep="\t")'
