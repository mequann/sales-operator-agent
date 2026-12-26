# What no Week 2 file shows

A limit is also a claim, so it needs a source. These are gaps we found by looking for evidence and finding none, on 21 December 2026, in the Week 2 repository at commit 3e05ff1.

- No file shows a security certification or an outside audit (no SOC 2, ISO 27001 or HIPAA anywhere in the repository).
- No file shows a review by a lawyer, or advice on law or compliance. Legal threats appear only as a reason to hand a customer to a person.
- No file shows a product built in any language or stack other than Node.js, and none shows a mobile app.
- No file shows a change delivered into a customer's own existing codebase. Every product in the records was built by the harness in a repository of its own.
- No file shows a real paying customer.

How we looked: `grep -rniE "lawyer|attorney|compliance|legal|soc ?2|iso ?27001|hipaa|python|django|react|mobile|swift" --include=*.md --include=*.js --include=*.json .`
