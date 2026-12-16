"""Login do Google em um clique e aviso de reunião. Nada aqui fala com o Google: o fluxo de login é trocado."""
import asyncio
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from friday import equipe, google_auth, proactive


class _Fluxo:
    """Faz o papel da página do Google: devolve um acesso com a identidade de quem entrou."""

    def __init__(self, escopos, falha=False):
        self.escopos, self.falha = escopos, falha

    def run_local_server(self, **_):
        if self.falha:
            raise AttributeError("ninguém respondeu")
        ident = json.dumps({"email": "ana@exemplo.com"}).encode()
        import base64
        meio = base64.urlsafe_b64encode(ident).decode().rstrip("=")
        return mock.Mock(id_token=f"a.{meio}.c", to_json=lambda: json.dumps(
            {"token": "t", "refresh_token": "r", "client_id": "c", "client_secret": "s", "scopes": self.escopos}))


class Google(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        raiz = Path(self.tmp.name)
        self.equipe = raiz / "equipe"
        self.equipe.mkdir()
        for nome, valor in (("CREDENTIALS", raiz / "dados" / "credentials.json"), ("TOKEN", raiz / "dados" / "token.json")):
            p = mock.patch.object(google_auth, nome, valor)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.dict(os.environ, {"ORBIT_EQUIPE_DIR": str(self.equipe)})
        p.start()
        self.addCleanup(p.stop)
        self.pedidos = []
        p = mock.patch.object(google_auth, "_fluxo", lambda arquivo, escopos: self.pedidos.append((arquivo, escopos)) or _Fluxo(escopos))
        p.start()
        self.addCleanup(p.stop)
        self.app = raiz / "baixado.json"
        self.app.write_text(json.dumps({"installed": {"client_id": "x.apps.exemplo", "client_secret": "y"}}), encoding="utf-8")

    def test_sem_o_app_da_produtora_ninguem_entra(self):
        self.assertEqual(google_auth.estado(), {"connected": False, "email": "", "comEmail": False, "disponivel": False, "daEquipe": False})
        with self.assertRaises(RuntimeError):
            google_auth.entrar()

    def test_o_app_da_equipe_serve_para_todo_mundo(self):
        with mock.patch.object(equipe, "compartilhando", lambda: True):
            self.assertTrue(google_auth.guardar_app(str(self.app))["paraTodos"])
        self.assertTrue((self.equipe / "google.json").exists())
        self.assertFalse(google_auth.CREDENTIALS.exists())
        self.assertEqual((google_auth.estado()["disponivel"], google_auth.estado()["daEquipe"]), (True, True))

    def test_sem_pasta_da_equipe_o_app_fica_so_aqui(self):
        with mock.patch.object(equipe, "compartilhando", lambda: False):
            self.assertFalse(google_auth.guardar_app(str(self.app))["paraTodos"])
        self.assertTrue(google_auth.CREDENTIALS.exists())
        self.assertFalse((self.equipe / "google.json").exists())

    def test_arquivo_errado_e_recusado(self):
        ruim = Path(self.tmp.name) / "ruim.json"
        ruim.write_text(json.dumps({"web": {"client_id": "x"}}), encoding="utf-8")
        with self.assertRaises(RuntimeError):
            google_auth.guardar_app(str(ruim))
        with self.assertRaises(RuntimeError):
            google_auth.guardar_app(str(Path(self.tmp.name) / "nao-existe.json"))

    def test_entrar_pede_so_a_agenda(self):
        (self.equipe / "google.json").write_text(self.app.read_text(encoding="utf-8"), encoding="utf-8")
        e = google_auth.entrar()
        self.assertEqual((e["connected"], e["email"], e["comEmail"]), (True, "ana@exemplo.com", False))
        arquivo, escopos = self.pedidos[0]
        self.assertEqual(arquivo, self.equipe / "google.json")
        self.assertIn(google_auth.AGENDA[0], escopos)
        self.assertFalse(set(google_auth.EMAIL) & set(escopos))
        self.assertFalse(google_auth.email_connected())
        self.assertTrue(google_auth.connected())
        with self.assertRaises(RuntimeError) as erro:
            google_auth.service("gmail", "v1")  # a assistente recebe uma frase, não um erro do Google
        self.assertIn("e-mail não foi liberado", str(erro.exception))

    def test_email_so_para_quem_pede(self):
        (self.equipe / "google.json").write_text(self.app.read_text(encoding="utf-8"), encoding="utf-8")
        self.assertTrue(google_auth.entrar(com_email=True)["comEmail"])
        self.assertTrue(google_auth.email_connected())

    def test_login_que_nao_termina_nao_deixa_nada(self):
        (self.equipe / "google.json").write_text(self.app.read_text(encoding="utf-8"), encoding="utf-8")
        with mock.patch.object(google_auth, "_fluxo", lambda a, e: _Fluxo(e, falha=True)):
            with self.assertRaises(RuntimeError):
                google_auth.entrar()
        self.assertFalse(google_auth.connected())
        google_auth.entrar()  # e dá para tentar de novo (a trava foi solta)

    def test_sair_apaga_o_acesso(self):
        (self.equipe / "google.json").write_text(self.app.read_text(encoding="utf-8"), encoding="utf-8")
        google_auth.entrar()
        self.assertFalse(google_auth.sair()["connected"])
        self.assertFalse(google_auth.TOKEN.exists())
        with self.assertRaises(RuntimeError):
            google_auth.credentials()  # nunca abre login sozinho no meio do bot


class Reuniao(unittest.TestCase):
    AGORA = datetime(2030, 1, 7, 9, 55, tzinfo=proactive.TZ)

    def avisar(self, eventos, estado=None):
        saida = []

        async def notify(texto, falado, kind="proactive", link=""):
            saida.append({"texto": texto, "kind": kind, "link": link})

        from friday import tools
        with mock.patch.object(tools, "list_events_raw", lambda inicio, fim, max_results=25: eventos):
            asyncio.run(proactive._meeting_alerts(self.AGORA, {} if estado is None else estado, notify))
        return saida

    def evento(self, minutos, **mais):
        return {"id": "e1", "summary": "Alinhamento", "start": {"dateTime": (self.AGORA + timedelta(minutes=minutos)).isoformat()}, **mais}

    def test_avisa_cinco_minutos_antes_com_o_link(self):
        (a,) = self.avisar([self.evento(5, hangoutLink="https://meet.google.com/abc-defg-hij")])
        self.assertEqual((a["kind"], a["link"]), ("meeting", "https://meet.google.com/abc-defg-hij"))
        self.assertIn("Alinhamento começa em 5 minutos", a["texto"])

    def test_avisa_uma_vez_so(self):
        estado = {}
        self.assertEqual(len(self.avisar([self.evento(5)], estado)), 1)
        self.assertEqual(self.avisar([self.evento(5)], estado), [])  # a conferida seguinte acha o mesmo evento

    def test_dia_inteiro_nao_avisa(self):
        self.assertEqual(self.avisar([{"id": "d", "summary": "Feriado", "start": {"date": "2030-01-07"}}]), [])

    def test_o_link_vem_do_meet_da_conferencia_ou_do_local(self):
        self.assertEqual(proactive.meeting_link({"conferenceData": {"entryPoints": [
            {"entryPointType": "phone", "uri": "tel:+1"}, {"entryPointType": "video", "uri": "https://exemplo.zoom.us/j/1"}]}}), "https://exemplo.zoom.us/j/1")
        self.assertEqual(proactive.meeting_link({"location": "Sala 2 ou https://teams.microsoft.com/l/meetup-join/1."}), "https://teams.microsoft.com/l/meetup-join/1")
        self.assertEqual(proactive.meeting_link({"location": "Rua das Flores, 10", "description": "pauta em https://exemplo.com/pauta"}), "")

    def test_evento_avisa_sem_botao_de_entrar(self):
        # Conta de empresa: o Google põe Meet em todo convite, até na festa.
        fim = (self.AGORA + timedelta(minutes=5, hours=4)).isoformat()
        (a,) = self.avisar([self.evento(5, summary="SAVE THE DATE: festa de fim de ano", end={"dateTime": fim},
                                        hangoutLink="https://meet.google.com/abc-defg-hij")])
        self.assertEqual((a["kind"], a["link"]), ("agenda", ""))
        self.assertNotIn("grave", a["texto"])
        (b,) = self.avisar([self.evento(5, summary="Oficina", location="Rua das Flores, 10 - Centro", hangoutLink="https://meet.google.com/x")])
        self.assertEqual(b["kind"], "agenda")
        self.assertIn("Local: Rua das Flores", b["texto"])


    def test_o_padrao_e_cinco_minutos(self):
        from friday import config
        self.assertEqual(config.MEETING_ALERT_MIN, int(os.getenv("MEETING_ALERT_MIN", "5")))


if __name__ == "__main__":
    unittest.main()


class Tipo(unittest.TestCase):
    """Reunião (call) ou evento? O link do Meet não decide: toda conta de empresa ganha um em cada convite."""
    MEET = {"hangoutLink": "https://meet.google.com/abc-defg-hij"}

    def tipo(self, titulo="Alinhamento", horas=1.0, **mais):
        inicio = datetime(2030, 1, 7, 10, 0, tzinfo=proactive.TZ)
        ev = {"id": "e1", "summary": titulo, "start": {"dateTime": inicio.isoformat()},
              "end": {"dateTime": (inicio + timedelta(hours=horas)).isoformat()}, **mais}
        return proactive.tipo_evento(ev, {})

    def test_call_com_link_e_reuniao(self):
        self.assertEqual(self.tipo("Semanal da equipe", 0.75, **self.MEET), "reuniao")
        self.assertEqual(self.tipo("Conversa", location="https://exemplo.zoom.us/j/1"), "reuniao")

    def test_titulo_de_festa_e_evento_mesmo_com_meet(self):
        for titulo in ("SAVE THE DATE: CONFRA", "Churrasco da firma", "Happy hour", "Aniversário da Ana", "Férias"):
            self.assertEqual(self.tipo(titulo, **self.MEET), "evento", titulo)

    def test_tres_horas_ou_mais_e_evento(self):
        self.assertEqual(self.tipo("Diária cliente", 8, **self.MEET), "evento")
        self.assertEqual(self.tipo("Oficina", 2, **self.MEET), "reuniao")

    def test_endereco_e_presencial(self):
        self.assertEqual(self.tipo("Oficina", 2, location="Rua das Flores, 10 - Centro", **self.MEET), "presencial")

    def test_quem_chama_de_reuniao_e_reuniao(self):
        self.assertEqual(self.tipo("Reunião do evento de lançamento", 4, location="Rua das Flores, 10", **self.MEET), "reuniao")

    def test_dia_inteiro_folga_e_foco_sao_evento(self):
        self.assertEqual(proactive.tipo_evento({"id": "d", "summary": "Entrega", "start": {"date": "2030-01-07"}}, {}), "evento")
        self.assertEqual(self.tipo("Fora do escritório", eventType="outOfOffice", **self.MEET), "evento")

    def test_sem_link_nem_endereco_e_compromisso(self):
        self.assertEqual(self.tipo("Dentista"), "compromisso")

    def test_a_correcao_da_pessoa_vale_para_a_serie(self):
        with tempfile.TemporaryDirectory() as pasta, mock.patch.object(proactive, "TIPO_FILE", Path(pasta) / "tipo.json"):
            ev = {"id": "s1_20300107", "recurringEventId": "s1", "summary": "Semanal", "start": {"dateTime": "2030-01-07T10:00:00-03:00"},
                  "end": {"dateTime": "2030-01-07T10:45:00-03:00"}, **self.MEET}
            self.assertEqual(proactive.tipo_evento(ev), "reuniao")
            proactive.corrigir_tipo("s1", "evento")
            self.assertEqual(proactive.tipo_evento({**ev, "id": "s1_20300114"}), "evento")
            proactive.corrigir_tipo("s1", "")  # volta para a regra
            self.assertEqual(proactive.tipo_evento(ev), "reuniao")
