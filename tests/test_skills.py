"""A central de skills (`friday/skills.py`), em pastas de mentira: nada aqui toca nas skills de verdade."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from friday import skills


def skill(pasta: Path, nome: str = "", descricao: str = "", corpo: str = "Passo a passo.\n") -> Path:
    pasta.mkdir(parents=True)
    cab = f"---\nname: {nome}\ndescription: {descricao}\n---\n" if nome else ""
    (pasta / "SKILL.md").write_text(cab + corpo, encoding="utf-8")
    return pasta


class TesteSkills(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        raiz = Path(self.tmp.name)
        self.casa, self.claude, self.codex, self.dados = raiz / "casa", raiz / "claude", raiz / "codex", raiz / "dados"
        for p in (self.claude, self.codex):
            p.mkdir()
        self.env = mock.patch.dict(os.environ, {"ORBIT_CLAUDE_DIR": str(self.claude), "ORBIT_CODEX_DIR": str(self.codex),
                                                "ORBIT_IA_DIR": str(self.dados)})
        self.env.start()
        skills._digitais.clear()
        self.corte = skill(self.casa / "Edicao" / "corte-teste", "Corte de teste", "Corta o que\n  não presta.")
        proposta = skill(self.casa / "Comercial" / "proposta-teste")
        (proposta / "modelos").mkdir()
        (proposta / "modelos" / "base.txt").write_text("modelo\n", encoding="utf-8")
        skill(self.casa / "solta-teste", "Solta")
        (self.casa / "Edicao" / "rascunho").mkdir()                     # pasta sem SKILL.md não é skill
        skill(self.casa / "_CONFIG" / "escondida")                      # pasta de configuração não é setor
        self.pasta = str(self.casa)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def estados(self, ident):
        return next(s for setor in skills.listar(self.pasta)["setores"] for s in setor["skills"] if s["id"] == ident)

    def test_lista_por_setor_com_nome_e_descricao(self):
        r = skills.listar(self.pasta)
        self.assertTrue(r["ok"])
        self.assertEqual([i["id"] for i in r["ias"]], ["claude", "codex"])
        self.assertEqual([(s["nome"], [x["id"] for x in s["skills"]]) for s in r["setores"]],
                         [("Comercial", ["proposta-teste"]), ("Edicao", ["corte-teste"]), ("Geral", ["solta-teste"])])
        corte = self.estados("corte-teste")
        self.assertEqual((corte["nome"], corte["descricao"], corte["estado"]), ("Corte de teste", "Corta o que não presta.", "ausente"))
        self.assertEqual(self.estados("proposta-teste")["nome"], "proposta-teste")  # sem cabeçalho, o nome da pasta

    def test_instalar_copia_para_todas_as_ias_e_nao_mexe_na_casa(self):
        antes = sorted(str(p.relative_to(self.casa)) for p in self.casa.rglob("*"))
        self.assertEqual(skills.instalar(self.pasta, "Comercial", "proposta-teste"), {"claude": "em_dia", "codex": "em_dia"})
        for ia in (self.claude, self.codex):
            self.assertEqual((ia / "skills" / "proposta-teste" / "modelos" / "base.txt").read_text(encoding="utf-8"), "modelo\n")
        self.assertEqual(self.estados("proposta-teste")["estado"], "em_dia")
        self.assertEqual(sorted(str(p.relative_to(self.casa)) for p in self.casa.rglob("*")), antes)

    def test_atualizar_guarda_a_versao_antiga(self):
        skills.instalar(self.pasta, "Edicao", "corte-teste")
        (self.claude / "skills" / "corte-teste" / "SKILL.md").write_text("versão mexida na máquina\n", encoding="utf-8")
        self.assertEqual(self.estados("corte-teste")["estados"], {"claude": "desatualizada", "codex": "em_dia"})
        self.assertEqual(self.estados("corte-teste")["estado"], "desatualizada")
        skills.instalar(self.pasta, "Edicao", "corte-teste")
        self.assertEqual(self.estados("corte-teste")["estado"], "em_dia")
        guardadas = list((self.dados / "skills_antigas" / "claude").iterdir())
        self.assertEqual(len(guardadas), 1)
        self.assertEqual((guardadas[0] / "SKILL.md").read_text(encoding="utf-8"), "versão mexida na máquina\n")
        self.assertFalse((self.dados / "skills_antigas" / "codex").exists())  # quem estava em dia não foi tocado

    def test_atualizar_todas_nao_instala_skill_nova(self):
        skills.instalar(self.pasta, "Edicao", "corte-teste")
        (self.corte / "SKILL.md").write_text("versão nova da casa\n", encoding="utf-8")
        self.assertEqual(skills.atualizar_todas(self.pasta), {"atualizadas": ["corte-teste"], "erros": []})
        self.assertEqual((self.codex / "skills" / "corte-teste" / "SKILL.md").read_text(encoding="utf-8"), "versão nova da casa\n")
        self.assertFalse((self.claude / "skills" / "proposta-teste").exists())
        self.assertEqual(skills.atualizar_todas(self.pasta), {"atualizadas": [], "erros": []})

    def test_mesma_skill_com_quebra_de_linha_do_windows_esta_em_dia(self):
        destino = self.claude / "skills" / "corte-teste"
        destino.mkdir(parents=True)
        (self.corte / "SKILL.md").write_bytes(b"linha um\nlinha dois\n")
        (destino / "SKILL.md").write_bytes(b"linha um\r\nlinha dois\r\n")
        self.assertEqual(self.estados("corte-teste")["estados"]["claude"], "em_dia")

    def test_recusa_nome_com_caminho_e_skill_que_sumiu(self):
        for setor, ident in (("Edicao", "../fora"), ("..", "corte-teste"), ("Edicao", ""), ("Edicao", "nao-existe")):
            with self.assertRaises(skills.Erro):
                skills.instalar(self.pasta, setor, ident)
        self.assertFalse((self.claude / "skills").exists())

    def test_sem_pasta_ou_pasta_fora_do_ar(self):
        self.assertEqual(skills.listar("")["motivo"], "Pasta de skills não definida.")
        r = skills.listar(str(self.casa / "nao-existe"))
        self.assertEqual((r["ok"], r["motivo"], r["setores"]), (False, "A pasta de skills não está acessível.", []))

    def test_maquina_sem_ia_nenhuma(self):
        self.claude.rmdir()
        self.codex.rmdir()
        self.assertEqual(self.estados("corte-teste")["estado"], "sem_ia")
        with self.assertRaises(skills.Erro):
            skills.instalar(self.pasta, "Edicao", "corte-teste")


if __name__ == "__main__":
    unittest.main()
