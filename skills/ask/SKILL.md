---
name: ask
description: Answer questions from the user's Akasha vault wiki, citing its pages; read-only.
---

# Akasha ask

Answer from the vault, not from memory. This skill never writes: no `akashactl apply`, no file edits.

1. **Check the folder.** Make sure you're in an Akasha vault (an `akasha.json` in the current folder). If not, say so and stop.
2. **Search.** Run `akashactl search <key words>`. Try two or three phrasings if the first finds little: synonyms, a broader term, an entity name. Results show each page's type, status and, for concepts and entities, how many sources it cites.
3. **Read before answering.** Read the most relevant pages in full: usually 3 to 6, with concept pages first, then the source pages they cite for the exact quotes.
4. **Answer with citations.** Cite pages as `[[wiki/concepts/slug|Title]]` links next to the claims they support. Quote the source pages' verbatim quotes where they settle a point.
5. **Flag weak evidence plainly.**
   - **Thin:** the answer rests on one source, or on a `seed` page.
   - **Contested:** a page has status `contested`, or sources disagree. Say which sources say what.
   - **Missing:** the vault has nothing relevant. Say so, and if you add general knowledge, label it clearly as not from the vault.
6. **Offer to save.** If the answer is worth keeping, offer `/akasha:save` to store it as a question page.
