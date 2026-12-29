# CV texts

<!--
Your approved CV texts, in one place. Every CV is made from this file: the base one and the ones tailored to a
posting (those are edited copies; this file is never changed by the plugin). Build it with:

  python3 -I <plugin>/skills/ats-apply/scripts/cv_build.py --from <this file> --out <folder>

HOW IT WORKS
- One "## " block per section. The order of the blocks is the order on the CV.
- Inside a block, "### en", "### pt-BR" … hold the text of each language. Add, remove or rename languages.
- One paragraph or bullet per line. Anything left empty is left out of the CV.
- A block is recognised by how its title starts, in English or Portuguese: Header, Summary, Skills,
  Experience (or "Exp → Company", one block per job), Projects, Education. Any other block is a section with
  the title you give it (Certifications, Languages, Publications, Volunteering …).
- To word a section title yourself in one language, start that language with "**Title:** Work history".
- **bold** and [a link](https://example.com) work; links must be http, https or mailto.

WHAT GOES IN EACH BLOCK
- Header: "- **Name:** …", then Title (optional), City, Phone, Email and as many links as you like.
- Summary (optional): a paragraph.
- Skills: "- **Label:** a, b, c".
- A job, a project or a degree:

      Mar 2023 – present | State, Country | remote
      Role — Company
      An optional paragraph.
      - A bullet.
      - **Label:** a bullet may start with a label.
      - **Stack:** the tools used in this job

  The first line is "dates | place | mode" (for a project it can be its link), the second "Role — Company"
  ("Degree — School"; a project may have only its name). The "—" is a long dash; "--" works too.
  A block may hold several entries when each one opens with its own "dates | place" line.
  The last bullet, "Stack", is optional: the tools used in that job, in line with your Skills. Outside tech,
  call it "Tools".
  A place is what the reader needs: "State, Country" for roles abroad, "City, State" for roles at home.

A complete example: skills/ats-apply/examples/cv-texts-jane-doe.md in the plugin.
A Notion page works instead of this file: see the profile index (README.md), "Your CV".
-->

## Header

### en

- **Name:**
- **Title:**
- **City:**
- **Phone:**
- **Email:**
- **LinkedIn:**

### pt-BR

- **Name:**
- **Title:**
- **City:**
- **Phone:**
- **Email:**
- **LinkedIn:**

## Summary

### en

### pt-BR

## Skills

### en

- **Tools:**
- **Spoken languages:**

### pt-BR

- **Ferramentas:**
- **Idiomas:**

## Experience

### en

- **Stack:**

### pt-BR

- **Stack:**

## Projects

### en

### pt-BR

## Education

### en

### pt-BR
